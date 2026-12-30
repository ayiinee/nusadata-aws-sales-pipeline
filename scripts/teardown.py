"""Export evidence first; explicitly empty project buckets before Terraform destroy."""
import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from botocore.exceptions import ClientError

from scripts.manage import ROOT, outputs, save, session, terraform


def verify_removed(base, cfg):
    checks = {}

    def absent(name, call, codes):
        for attempt in range(12):
            try:
                call()
            except ClientError as error:
                code = error.response["Error"]["Code"]
                if code in codes:
                    checks[name] = code
                    return
                raise
            if attempt < 11:
                time.sleep(5)
        raise RuntimeError(f"Resource still exists: {name}")

    s3 = base.client("s3")
    for purpose, bucket in cfg["bucket_names"].items():
        absent(f"bucket_{purpose}", lambda b=bucket: s3.head_bucket(Bucket=b, ExpectedBucketOwner=cfg["account_id"]), {"404", "NoSuchBucket", "NotFound"})
    absent("processor", lambda: base.client("lambda").get_function(FunctionName=cfg["function_name"]), {"ResourceNotFoundException"})
    absent("event_source_mapping", lambda: base.client("lambda").get_event_source_mapping(UUID=cfg["event_source_mapping_uuid"]), {"ResourceNotFoundException"})
    absent("ledger", lambda: base.client("dynamodb").describe_table(TableName=cfg["ledger_table_name"]), {"ResourceNotFoundException"})
    absent("glue_database", lambda: base.client("glue").get_database(Name=cfg["database_name"]), {"EntityNotFoundException"})
    absent("athena_workgroup", lambda: base.client("athena").get_work_group(WorkGroup=cfg["workgroup_name"]), {"InvalidRequestException"})
    for key in ("ingest_queue_url", "dlq_url"):
        absent(key, lambda k=key: base.client("sqs").get_queue_attributes(QueueUrl=cfg[k], AttributeNames=["QueueArn"]), {"AWS.SimpleQueueService.NonExistentQueue", "QueueDoesNotExist"})
    absent("ops_topic", lambda: base.client("sns").get_topic_attributes(TopicArn=cfg["ops_topic_arn"]), {"NotFound", "NotFoundException"})
    roles = [*cfg["uploader_role_arns"].values(), cfg["analyst_role_arn"], "nusadata-dev-processor-role"]
    for role in roles:
        name = role.rsplit("/", 1)[-1]
        absent(name, lambda n=name: base.client("iam").get_role(RoleName=n), {"NoSuchEntity", "NoSuchEntityException"})
    alarms = base.client("cloudwatch").describe_alarms(AlarmNamePrefix="nusadata-dev-")
    if alarms.get("MetricAlarms") or alarms.get("CompositeAlarms"):
        raise RuntimeError("Project CloudWatch alarms remain")
    checks["alarms"] = "absent"
    log_group = f'/aws/lambda/{cfg["function_name"]}'
    logs = base.client("logs").describe_log_groups(logGroupNamePrefix=log_group)["logGroups"]
    if any(group["logGroupName"] == log_group for group in logs):
        raise RuntimeError("Project Log group remains")
    checks["log_group"] = "absent"
    state = terraform("state", "list", capture=True).stdout.splitlines()
    managed = [entry for entry in state if not entry.startswith("data.")]
    if managed:
        raise RuntimeError("Terraform still manages resources: " + ", ".join(managed))
    checks["terraform_managed_resources"] = managed
    return checks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-account", required=True)
    parser.add_argument("--auto-approve", action="store_true", help="Confirm the project resource deletion without an interactive Terraform prompt")
    parser.add_argument("--evidence", type=Path, help="Directory for teardown verification evidence")
    args = parser.parse_args()
    evidence = args.evidence or ROOT / "evidence" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") / "teardown"
    deployment_record = evidence / "deployment-outputs.json"
    cfg = outputs()
    if not all(key in cfg for key in ("region", "account_id", "bucket_names", "event_source_mapping_uuid")):
        if not deployment_record.is_file():
            raise RuntimeError("Terraform outputs are incomplete; resume with the original --evidence directory")
        recorded = json.loads(deployment_record.read_text(encoding="utf-8"))
        if any(cfg[key] != recorded[key] for key in ("account_id", "region", "bucket_names") if key in cfg):
            raise ValueError("Current outputs differ from the saved deployment record")
        cfg = recorded
    base = session(region=cfg["region"])
    account = base.client("sts").get_caller_identity()["Account"]
    if args.confirm_account != account or account != cfg["account_id"]:
        raise ValueError("Account confirmation does not match the deployment")
    expected = {purpose: f'nusadata-dev-{purpose}-{account}-{cfg["region"]}' for purpose in ("raw", "curated", "quarantine", "results")}
    if cfg["bucket_names"] != expected:
        raise ValueError("Terraform outputs do not match the four expected project buckets")
    save(deployment_record, cfg)
    s3 = base.client("s3")
    for bucket in expected.values():
        try:
            s3.head_bucket(Bucket=bucket, ExpectedBucketOwner=account)
        except ClientError as error:
            if error.response["Error"]["Code"] in ("404", "NoSuchBucket", "NotFound"):
                print("Project bucket already absent:", bucket, flush=True)
                continue
            raise
        for page in s3.get_paginator("list_multipart_uploads").paginate(Bucket=bucket):
            for upload in page.get("Uploads", []):
                s3.abort_multipart_upload(Bucket=bucket, Key=upload["Key"], UploadId=upload["UploadId"])
        for page in s3.get_paginator("list_object_versions").paginate(Bucket=bucket):
            objects = [{"Key": item["Key"], "VersionId": item["VersionId"]} for field in ("Versions", "DeleteMarkers") for item in page.get(field, [])]
            for start in range(0, len(objects), 1000):
                result = s3.delete_objects(Bucket=bucket, Delete={"Objects": objects[start:start + 1000]})
                if result.get("Errors"):
                    raise RuntimeError(str(result["Errors"]))
        # Covers unversioned buckets as well.
        for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket):
            objects = [{"Key": item["Key"]} for item in page.get("Contents", [])]
            if objects:
                result = s3.delete_objects(Bucket=bucket, Delete={"Objects": objects})
                if result.get("Errors"):
                    raise RuntimeError(str(result["Errors"]))
        print("Emptied project bucket:", bucket, flush=True)
    destroy_options = ["-auto-approve", "-input=false"] if args.auto_approve else []
    terraform("destroy", *destroy_options)
    save(evidence / "verified-removal.json", verify_removed(base, cfg))
    print("Verified project resources are absent. Evidence:", evidence)


if __name__ == "__main__":
    main()
