"""Small, bounded AWS operations for the NusaData demonstration."""
import argparse
import csv
import io
import json
import os
import re
import shutil
import subprocess
import time
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import quote_plus

import boto3
from botocore import UNSIGNED
from botocore.config import Config
from botocore.exceptions import ClientError

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ["JKT/2026-11-01/batch-001.csv", "BDG/2026-11-02/batch-001.csv", "JKT/2026-11-01/invalid-001.csv"]


def save(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, default=str) + "\n", encoding="utf-8")


def terraform(*args, capture=False):
    binary = os.environ.get("TERRAFORM_BIN") or shutil.which("terraform")
    if not binary:
        raise RuntimeError("Terraform is not on PATH; reopen your terminal or set TERRAFORM_BIN.")
    return subprocess.run([binary, "-chdir=" + str(ROOT / "infrastructure"), *args],
                          check=True, text=True, capture_output=capture)


def outputs():
    return {key: item["value"] for key, item in json.loads(terraform("output", "-json", capture=True).stdout).items()}


def session(profile=None, region="ap-southeast-2"):
    if profile is None and not (os.environ.get("AWS_ACCESS_KEY_ID") or os.environ.get("AWS_WEB_IDENTITY_TOKEN_FILE")):
        profile = os.environ.get("AWS_PROFILE", "nusatix-dev")
    return boto3.Session(profile_name=profile, region_name=region)


def assume(base, arn):
    credentials = base.client("sts").assume_role(RoleArn=arn, RoleSessionName="nusadata-verification")["Credentials"]
    return boto3.Session(aws_access_key_id=credentials["AccessKeyId"],
                         aws_secret_access_key=credentials["SecretAccessKey"],
                         aws_session_token=credentials["SessionToken"], region_name=base.region_name)


def source_event(source):
    return {"Records": [{"eventSource": "aws:s3", "eventName": "ObjectCreated:Put", "s3": {
        "bucket": {"name": source["bucket"]},
        "object": {"key": quote_plus(source["key"], safe="/"), "versionId": source["version_id"]},
    }}]}


def upload(base, cfg):
    from src.transformer import make_source_id
    s3 = base.client("s3")
    manifest = []
    for relative in FIXTURES:
        body = (ROOT / "fixtures" / relative).read_bytes()
        key = "incoming/" + relative
        bucket = cfg["bucket_names"]["raw"]
        try:
            old = s3.get_object(Bucket=bucket, Key=key)
            try:
                if old["Body"].read() != body:
                    raise RuntimeError(f"Existing source differs; use a new immutable key: {key}")
            finally:
                old["Body"].close()
            version = old["VersionId"]
            action = "EXISTING_VERSION_REUSED"
        except ClientError as error:
            if error.response["Error"]["Code"] not in ("NoSuchKey", "404"):
                raise
            uploader = assume(base, cfg["uploader_role_arns"][relative.split("/")[0]]).client("s3")
            response = uploader.put_object(Bucket=bucket, Key=key, Body=body, IfNoneMatch="*")
            version = response["VersionId"]
            action = "CREATED_BY_UPLOADER_ROLE"
        manifest.append({"bucket": bucket, "key": key, "version_id": version,
                         "source_id": make_source_id(bucket, key, version), "action": action})
        print(action, key)
    save(ROOT / ".local" / "sources.json", manifest)
    return manifest


def wait_ledger(base, cfg, sources, timeout=180):
    table = base.resource("dynamodb").Table(cfg["ledger_table_name"])
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        items = [table.get_item(Key={"source_id": source["source_id"]}, ConsistentRead=True).get("Item", {}) for source in sources]
        if all(item.get("status") in ("ACCEPTED", "REJECTED") for item in items):
            return items
        time.sleep(3)
    raise TimeoutError("Sources did not finish; inspect logs and the DLQ before retrying.")


def register_partitions(base, cfg):
    glue = base.client("glue")
    table = glue.get_table(DatabaseName=cfg["database_name"], Name=cfg["table_name"])["Table"]
    discovered = set()
    for page in base.client("s3").get_paginator("list_objects_v2").paginate(Bucket=cfg["bucket_names"]["curated"], Prefix="sales/"):
        for item in page.get("Contents", []):
            match = re.fullmatch(r"sales/sale_date=([0-9]{4}-[0-9]{2}-[0-9]{2})/branch_id=(JKT|BDG)/[0-9a-f]{64}\.jsonl", item["Key"])
            if match:
                discovered.add(match.groups())
    partitions = []
    for day, branch in sorted(discovered):
        storage = dict(table["StorageDescriptor"])
        storage["Location"] = f's3://{cfg["bucket_names"]["curated"]}/sales/sale_date={day}/branch_id={branch}/'
        partitions.append({"Values": [day, branch], "StorageDescriptor": storage})
    for start in range(0, len(partitions), 100):
        response = glue.batch_create_partition(DatabaseName=cfg["database_name"], TableName=cfg["table_name"], PartitionInputList=partitions[start:start + 100])
        failures = [error for error in response.get("Errors", []) if error["ErrorDetail"]["ErrorCode"] != "AlreadyExistsException"]
        if failures:
            raise RuntimeError(str(failures))


def query(base, cfg, sql, timeout=90):
    athena = base.client("athena")
    query_id = athena.start_query_execution(QueryString=sql, WorkGroup=cfg["workgroup_name"],
                                          QueryExecutionContext={"Database": cfg["database_name"]})["QueryExecutionId"]
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        execution = athena.get_query_execution(QueryExecutionId=query_id)["QueryExecution"]
        state = execution["Status"]["State"]
        if state == "SUCCEEDED":
            rows = []
            for page in athena.get_paginator("get_query_results").paginate(QueryExecutionId=query_id):
                rows.extend([[cell.get("VarCharValue", "") for cell in row["Data"]] for row in page["ResultSet"]["Rows"]])
            return {"execution_id": query_id, "statistics": execution["Statistics"],
                    "result_location": execution["ResultConfiguration"]["OutputLocation"], "rows": rows}
        if state in ("FAILED", "CANCELLED"):
            raise RuntimeError(f"Athena {query_id}: {execution['Status']}")
        time.sleep(2)
    athena.stop_query_execution(QueryExecutionId=query_id)
    raise TimeoutError(f"Stopped timed-out query {query_id}")


def verify_queries(base, cfg, evidence):
    analyst = assume(base, cfg["analyst_role_arn"])
    results = {}
    for name in ("totals", "daily", "branches", "products", "partition"):
        result = query(analyst, cfg, (ROOT / "sql" / f"{name}.sql").read_text())
        results[name] = result
        save(evidence / f"query-{name}.json", result)
        with (evidence / f"query-{name}.csv").open("w", newline="", encoding="utf-8") as stream:
            csv.writer(stream).writerows(result["rows"])
    assert results["totals"]["rows"][1] == ["4", "7", "450000"], results["totals"]
    assert results["daily"]["rows"][1:] == [["2026-11-01", "250000"], ["2026-11-02", "200000"]]
    assert results["branches"]["rows"][1:] == [["BDG", "200000"], ["JKT", "250000"]]
    assert results["products"]["rows"][1:] == [["P001", "5", "175000"], ["P002", "1", "150000"], ["P003", "1", "125000"]]
    assert results["partition"]["rows"][1] == ["2", "3", "250000"]
    comparison = {name: results[name]["statistics"].get("DataScannedInBytes", 0) for name in ("totals", "partition")}
    save(evidence / "partition-comparison.json", comparison)
    print("Athena verified: 4 rows, 7 units, IDR 450000; bytes scanned:", comparison)
    return results


def denied(call):
    try:
        response = call()
        if isinstance(response, dict) and "Body" in response:
            response["Body"].close()
    except ClientError as error:
        code = error.response["Error"]["Code"]
        if code in ("AccessDenied", "AccessDeniedException", "403", "PreconditionFailed", "412"):
            return code
        raise
    raise AssertionError("Expected access denial, but the request succeeded")


def security(base, cfg, sources, evidence):
    s3 = base.client("s3")
    objects = s3.list_objects_v2(Bucket=cfg["bucket_names"]["curated"], Prefix="sales/").get("Contents", [])
    curated_key = objects[0]["Key"]
    uploader = assume(base, cfg["uploader_role_arns"]["JKT"]).client("s3")
    analyst = assume(base, cfg["analyst_role_arn"]).client("s3")
    results = {
        "uploader_cannot_read_curated": denied(lambda: uploader.get_object(Bucket=cfg["bucket_names"]["curated"], Key=curated_key)),
        "analyst_cannot_read_raw": denied(lambda: analyst.get_object(Bucket=sources[0]["bucket"], Key=sources[0]["key"], VersionId=sources[0]["version_id"])),
        "uploader_wrong_branch": denied(lambda: uploader.put_object(Bucket=sources[0]["bucket"], Key="incoming/BDG/permission-probe.csv", Body=b"", IfNoneMatch="*")),
        "raw_requires_conditional_write": denied(lambda: s3.put_object(Bucket=sources[0]["bucket"], Key="incoming/JKT/permission-probe.csv", Body=b"")),
        "raw_cannot_overwrite": denied(lambda: uploader.put_object(Bucket=sources[0]["bucket"], Key=sources[0]["key"], Body=b"do-not-overwrite", IfNoneMatch="*")),
    }
    anonymous = base.client("s3", config=Config(signature_version=UNSIGNED))
    for purpose, bucket in cfg["bucket_names"].items():
        results["anonymous_" + purpose] = denied(lambda b=bucket: anonymous.list_objects_v2(Bucket=b, MaxKeys=1))
        existing = s3.list_objects_v2(Bucket=bucket, MaxKeys=1).get("Contents", [])
        if not existing:
            raise AssertionError("Expected an existing object for anonymous GET proof: " + purpose)
        key = existing[0]["Key"]
        results["anonymous_object_" + purpose] = denied(lambda b=bucket, k=key: anonymous.get_object(Bucket=b, Key=k))
    save(evidence / "access-tests.json", results)
    print("Access restrictions verified with assumed roles and unsigned requests")


def duplicate(base, cfg, sources, evidence):
    s3 = base.client("s3")
    bucket = cfg["bucket_names"]["curated"]
    before = sorted(obj["Key"] for obj in s3.list_objects_v2(Bucket=bucket, Prefix="sales/").get("Contents", []))
    source = next(source for source in sources if "invalid" not in source["key"])
    event = {"Records": [{"messageId": "manual-duplicate", "body": json.dumps(source_event(source))}]}
    result = base.client("lambda").invoke(FunctionName=cfg["function_name"], Payload=json.dumps(event).encode())
    payload = json.loads(result["Payload"].read())
    assert not result.get("FunctionError") and payload == {"batchItemFailures": []}, payload
    after = sorted(obj["Key"] for obj in s3.list_objects_v2(Bucket=bucket, Prefix="sales/").get("Contents", []))
    assert before == after
    save(evidence / "duplicate.json", {"source": source, "before": before, "after": after, "response": payload})
    verify_queries(base, cfg, evidence)


def monitoring(base, cfg, evidence):
    alarms = base.client("cloudwatch").describe_alarms(AlarmNamePrefix="nusadata-dev-")["MetricAlarms"]
    subscriptions = base.client("sns").list_subscriptions_by_topic(TopicArn=cfg["ops_topic_arn"])["Subscriptions"]
    # Never store recipient addresses in shareable evidence.
    save(evidence / "monitoring.json", {
        "alarms": [{"name": alarm["AlarmName"], "state": alarm["StateValue"]} for alarm in alarms],
        "email_confirmed": any(sub["Protocol"] == "email" and sub["SubscriptionArn"] != "PendingConfirmation" for sub in subscriptions),
    })
    print("Alarm configuration saved; email confirmation:", any(sub["SubscriptionArn"] != "PendingConfirmation" for sub in subscriptions))


def cost(base, evidence, start=None, end=None):
    today = datetime.now(timezone.utc).date()
    start = start or today.replace(day=1)
    end = end or today
    if start > end or end > today:
        raise ValueError("Choose a completed billing interval with an exclusive end date no later than today (UTC)")
    if start == end:
        save(evidence / "cost.json", {"status": "PENDING", "reason": "No complete day in the selected interval"})
        return
    try:
        response = base.client("ce", region_name="us-east-1").get_cost_and_usage(
            TimePeriod={"Start": start.isoformat(), "End": end.isoformat()}, Granularity="DAILY", Metrics=["UnblendedCost"],
            GroupBy=[{"Type": "DIMENSION", "Key": "RECORD_TYPE"}],
        )
        save(evidence / "cost.json", {"scope": "account-wide; not solely NusaData", "response": response})
    except ClientError as error:
        save(evidence / "cost.json", {"status": "PENDING", "error_code": error.response["Error"]["Code"], "action": "Export actual costs, credits and cash charged from AWS Billing after usage appears"})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["upload", "verify", "security", "duplicate", "monitoring", "cost"])
    parser.add_argument("--profile", default=None)
    parser.add_argument("--evidence", default=None)
    parser.add_argument("--start", type=date.fromisoformat, help="Cost interval start (inclusive, UTC date)")
    parser.add_argument("--end", type=date.fromisoformat, help="Cost interval end (exclusive, UTC date)")
    args = parser.parse_args()
    if args.command != "cost" and (args.start or args.end):
        parser.error("--start and --end are only valid for the cost command")
    evidence = Path(args.evidence) if args.evidence else ROOT / "evidence" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") / args.command
    evidence.mkdir(parents=True, exist_ok=True)
    if args.command == "cost":
        cost(session(args.profile), evidence, args.start, args.end)
        print("Evidence:", evidence)
        return
    cfg = outputs()
    base = session(args.profile, cfg["region"])
    if args.command == "upload":
        sources = upload(base, cfg)
        save(evidence / "sources.json", sources)
        save(evidence / "ledger.json", wait_ledger(base, cfg, sources))
    elif args.command == "verify":
        register_partitions(base, cfg)
        verify_queries(base, cfg, evidence)
    elif args.command in ("security", "duplicate"):
        sources = json.loads((ROOT / ".local" / "sources.json").read_text())
        globals()[args.command](base, cfg, sources, evidence)
    elif args.command == "monitoring":
        monitoring(base, cfg, evidence)
    print("Evidence:", evidence)


if __name__ == "__main__":
    main()
