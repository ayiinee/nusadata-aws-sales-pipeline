"""Isolated raw replay, output-crash recovery, and real SQS/DLQ recovery.

The production mapping is paused while a temporary Lambda configuration uses
an empty recovery bucket and ledger. Original configuration is restored in finally.
"""
import argparse
import json
import time
from datetime import datetime, timezone

from botocore.exceptions import ClientError

from scripts.manage import ROOT, outputs, query, save, session, source_event


def wait_mapping(client, identifier, expected):
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        if client.get_event_source_mapping(UUID=identifier)["State"] == expected:
            return
        time.sleep(3)
    raise TimeoutError("Mapping did not reach " + expected)


def configure(client, function, variables):
    client.update_function_configuration(FunctionName=function, Environment={"Variables": variables})
    client.get_waiter("function_updated_v2").wait(FunctionName=function, WaiterConfig={"Delay": 3, "MaxAttempts": 40})


def invoke(client, function, sources):
    event = {"Records": [{"messageId": f"replay-{index}", "body": json.dumps(source_event(source))} for index, source in enumerate(sources)]}
    response = client.invoke(FunctionName=function, Payload=json.dumps(event).encode())
    body = json.loads(response["Payload"].read())
    if response.get("FunctionError"):
        raise RuntimeError(str(body))
    return body


def empty_recovery(s3, bucket, table):
    # Only the exact recovery bucket and ledger supplied by this script are used.
    if "-recovery-" not in bucket or not table.name.startswith("nusadata-dev-recovery-"):
        raise ValueError("Refusing cleanup outside recovery resources")
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket):
        objects = [{"Key": item["Key"]} for item in page.get("Contents", [])]
        if objects:
            s3.delete_objects(Bucket=bucket, Delete={"Objects": objects})
    for page in table.meta.client.get_paginator("scan").paginate(TableName=table.name):
        with table.batch_writer() as writer:
            for item in page["Items"]:
                writer.delete_item(Key={"source_id": item["source_id"]})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dlq", action="store_true", help="Include real retries and DLQ arrival (about 15-20 minutes).")
    parser.add_argument("--profile")
    args = parser.parse_args()
    cfg = outputs()
    base = session(args.profile, cfg["region"])
    s3, lam, iam, sqs, glue = [base.client(service) for service in ("s3", "lambda", "iam", "sqs", "glue")]
    account = cfg["account_id"]
    bucket = f'nusadata-dev-recovery-{account}-{cfg["region"]}'
    table_name = "nusadata-dev-recovery-ledger"
    database = "nusadata_dev_recovery"
    role_name = "nusadata-dev-processor-role"
    function = cfg["function_name"]
    mapping = cfg["event_source_mapping_uuid"]
    evidence = ROOT / "evidence" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") / "recovery"
    evidence.mkdir(parents=True, exist_ok=True)
    sources = [source for source in json.loads((ROOT / ".local" / "sources.json").read_text()) if "invalid" not in source["key"]]
    original = lam.get_function_configuration(FunctionName=function)["Environment"]["Variables"]
    original_state = lam.get_event_source_mapping(UUID=mapping)["State"]
    if original_state != "Enabled":
        raise RuntimeError("Expected enabled production mapping before recovery test")
    original_fault = original.get("DEMO_FAULT_MODE", "")
    if original_fault:
        raise RuntimeError("Remove existing demo fault before starting")
    queue_counts = sqs.get_queue_attributes(QueueUrl=cfg["ingest_queue_url"], AttributeNames=["ApproximateNumberOfMessages", "ApproximateNumberOfMessagesNotVisible"])["Attributes"]
    dlq_count = sqs.get_queue_attributes(QueueUrl=cfg["dlq_url"], AttributeNames=["ApproximateNumberOfMessages"])["Attributes"]
    if any(int(value) for value in queue_counts.values()) or int(dlq_count["ApproximateNumberOfMessages"]):
        raise RuntimeError("Queues must be empty before isolated recovery demonstration")
    # Refuse to adopt pre-existing resources: a previous run must be reviewed first.
    if bucket in [item["Name"] for item in s3.list_buckets()["Buckets"]]:
        raise RuntimeError("Recovery bucket already exists; inspect previous recovery resources first")
    tags = [{"Key": "Project", "Value": "NusaData"}, {"Key": "Environment", "Value": "dev"}, {"Key": "Owner", "Value": "Alvin"}]
    s3.create_bucket(Bucket=bucket, CreateBucketConfiguration={"LocationConstraint": cfg["region"]})
    s3.put_public_access_block(Bucket=bucket, PublicAccessBlockConfiguration={key: True for key in ("BlockPublicAcls", "IgnorePublicAcls", "BlockPublicPolicy", "RestrictPublicBuckets")})
    s3.put_bucket_ownership_controls(Bucket=bucket, OwnershipControls={"Rules": [{"ObjectOwnership": "BucketOwnerEnforced"}]})
    s3.put_bucket_encryption(Bucket=bucket, ServerSideEncryptionConfiguration={"Rules": [{"ApplyServerSideEncryptionByDefault": {"SSEAlgorithm": "AES256"}}]})
    s3.put_bucket_tagging(Bucket=bucket, Tagging={"TagSet": tags})
    s3.put_bucket_policy(Bucket=bucket, Policy=json.dumps({"Version": "2012-10-17", "Statement": [{"Effect": "Deny", "Principal": "*", "Action": "s3:*", "Resource": [f"arn:aws:s3:::{bucket}", f"arn:aws:s3:::{bucket}/*"], "Condition": {"Bool": {"aws:SecureTransport": "false"}}}]}))
    table = base.resource("dynamodb").create_table(TableName=table_name, BillingMode="PAY_PER_REQUEST", KeySchema=[{"AttributeName": "source_id", "KeyType": "HASH"}], AttributeDefinitions=[{"AttributeName": "source_id", "AttributeType": "S"}], Tags=tags)
    table.wait_until_exists()
    temporary = dict(original, CURATED_BUCKET=bucket, QUARANTINE_BUCKET=bucket, LEDGER_TABLE=table_name)
    recovery_state = {"bucket": bucket, "table": table_name, "database": database, "function": function, "mapping": mapping, "original_environment": original, "role": role_name}
    save(ROOT / ".local" / "recovery-state.json", recovery_state)
    permission = {"Version": "2012-10-17", "Statement": [
        {"Effect": "Allow", "Action": "s3:PutObject", "Resource": f"arn:aws:s3:::{bucket}/*"},
        {"Effect": "Allow", "Action": ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem"], "Resource": table.table_arn},
    ]}
    try:
        lam.update_event_source_mapping(UUID=mapping, Enabled=False)
        wait_mapping(lam, mapping, "Disabled")
        iam.put_role_policy(RoleName=role_name, PolicyName="nusadata-dev-recovery-access", PolicyDocument=json.dumps(permission))
        configure(lam, function, temporary)
        time.sleep(10)  # Allow temporary IAM permissions to propagate.
        assert not s3.list_objects_v2(Bucket=bucket).get("Contents")
        save(evidence / "initial-empty-state.json", {"bucket": bucket, "ledger_items": table.item_count, "curated_objects": 0})
        result = invoke(lam, function, sources)
        assert result == {"batchItemFailures": []}, result
        source_table = glue.get_table(DatabaseName=cfg["database_name"], Name=cfg["table_name"])["Table"]
        glue.create_database(DatabaseInput={"Name": database})
        storage = dict(source_table["StorageDescriptor"])
        storage["Location"] = f"s3://{bucket}/sales/"
        glue.create_table(DatabaseName=database, TableInput={"Name": "sales_curated", "TableType": "EXTERNAL_TABLE", "Parameters": {"EXTERNAL": "TRUE"}, "StorageDescriptor": storage, "PartitionKeys": source_table["PartitionKeys"]})
        parts = []
        for day, branch in [("2026-11-01", "JKT"), ("2026-11-02", "BDG")]:
            part_storage = dict(storage, Location=f"s3://{bucket}/sales/sale_date={day}/branch_id={branch}/")
            parts.append({"Values": [day, branch], "StorageDescriptor": part_storage})
        glue.batch_create_partition(DatabaseName=database, TableName="sales_curated", PartitionInputList=parts)
        recovery_cfg = dict(cfg, database_name=database)
        totals = query(base, recovery_cfg, "SELECT count(*) AS row_count, sum(quantity) AS units, sum(revenue_idr) AS revenue_idr FROM sales_curated")
        assert totals["rows"][1] == ["4", "7", "450000"], totals
        save(evidence / "raw-replay-query.json", totals)
        print("Raw replay verified against separate recovery table: 4 rows, 7 units, IDR 450000", flush=True)

        empty_recovery(s3, bucket, table)
        configure(lam, function, dict(temporary, DEMO_FAULT_MODE="crash_after_output"))
        crashed = invoke(lam, function, sources[:1])
        assert crashed["batchItemFailures"], crashed
        key = s3.list_objects_v2(Bucket=bucket, Prefix="sales/")["Contents"][0]["Key"]
        before = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
        ledger_before = table.get_item(Key={"source_id": sources[0]["source_id"]}, ConsistentRead=True)["Item"]
        save(evidence / "crash-in-progress.json", ledger_before)
        configure(lam, function, temporary)
        while time.time() < int(ledger_before["lease_expires_at"]):
            time.sleep(min(5, max(0.1, int(ledger_before["lease_expires_at"]) - time.time())))
        recovered = invoke(lam, function, sources[:1])
        assert recovered == {"batchItemFailures": []}, recovered
        after = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
        assert before == after
        assert len(s3.list_objects_v2(Bucket=bucket, Prefix="sales/")["Contents"]) == 1
        save(evidence / "crash-recovery.json", {"response": recovered, "identical_output_bytes": True, "output_count": 1, "ledger": table.get_item(Key={"source_id": sources[0]["source_id"]}, ConsistentRead=True)["Item"]})
        print("Crash window verified: identical output after lease recovery", flush=True)

        if args.dlq:
            empty_recovery(s3, bucket, table)
            deny_policy = {"Version": "2012-10-17", "Statement": [{"Effect": "Deny", "Action": "s3:PutObject", "Resource": f"arn:aws:s3:::{bucket}/sales/*"}]}
            iam.put_role_policy(RoleName=role_name, PolicyName="nusadata-dev-demo-deny", PolicyDocument=json.dumps(deny_policy))
            time.sleep(10)
            lam.update_event_source_mapping(UUID=mapping, Enabled=True)
            wait_mapping(lam, mapping, "Enabled")
            sqs.send_message(QueueUrl=cfg["ingest_queue_url"], MessageBody=json.dumps(source_event(sources[0])))
            print("Curated writes denied for recovery target; waiting for real SQS retries and DLQ arrival (~15-20 minutes)", flush=True)
            deadline = time.monotonic() + 1500
            snapshots = []
            while time.monotonic() < deadline:
                attrs = sqs.get_queue_attributes(QueueUrl=cfg["dlq_url"], AttributeNames=["ApproximateNumberOfMessages"])["Attributes"]
                snapshots.append({"timestamp": datetime.now(timezone.utc).isoformat(), "dlq_visible": int(attrs["ApproximateNumberOfMessages"])})
                if int(attrs["ApproximateNumberOfMessages"]) > 0:
                    break
                time.sleep(20)
            else:
                raise TimeoutError("No DLQ message within the bounded recovery test")
            save(evidence / "dlq-arrival.json", snapshots)
            # Capture the actual message receive count, then make it visible for redrive.
            messages = sqs.receive_message(QueueUrl=cfg["dlq_url"], MaxNumberOfMessages=1, MessageSystemAttributeNames=["All"]).get("Messages", [])
            if messages:
                save(evidence / "dlq-message.json", {"message_id": messages[0]["MessageId"], "attributes": messages[0].get("Attributes", {})})
                sqs.change_message_visibility(QueueUrl=cfg["dlq_url"], ReceiptHandle=messages[0]["ReceiptHandle"], VisibilityTimeout=0)
            iam.delete_role_policy(RoleName=role_name, PolicyName="nusadata-dev-demo-deny")
            time.sleep(10)
            dlq_arn = sqs.get_queue_attributes(QueueUrl=cfg["dlq_url"], AttributeNames=["QueueArn"])["Attributes"]["QueueArn"]
            move = sqs.start_message_move_task(SourceArn=dlq_arn, DestinationArn=cfg["ingest_queue_arn"], MaxNumberOfMessagesPerSecond=1)
            save(evidence / "redrive.json", {"task_started": bool(move.get("TaskHandle"))})
            from scripts.manage import wait_ledger
            recovered_items = wait_ledger(base, dict(cfg, ledger_table_name=table_name), sources[:1], timeout=300)
            assert recovered_items[0]["status"] == "ACCEPTED"
            assert int(recovered_items[0]["row_count"]) == 2
            assert int(recovered_items[0]["revenue_idr"]) == 250000
            save(evidence / "redrive-ledger.json", recovered_items)
            print("Real DLQ redrive recovered successfully", flush=True)
    finally:
        # Restore the main processor even when an assertion or AWS call fails.
        lam.update_event_source_mapping(UUID=mapping, Enabled=False)
        wait_mapping(lam, mapping, "Disabled")
        try:
            iam.delete_role_policy(RoleName=role_name, PolicyName="nusadata-dev-demo-deny")
        except ClientError as error:
            if error.response["Error"]["Code"] != "NoSuchEntity":
                raise
        configure(lam, function, original)
        iam.delete_role_policy(RoleName=role_name, PolicyName="nusadata-dev-recovery-access")
        lam.update_event_source_mapping(UUID=mapping, Enabled=True)
        wait_mapping(lam, mapping, "Enabled")
        save(evidence / "restored-primary.json", {"environment_restored": True, "mapping_enabled": True, "temporary_deny_removed": True})
    # Evidence has been exported; remove only explicitly named recovery resources.
    empty_recovery(s3, bucket, table)
    glue.delete_table(DatabaseName=database, Name="sales_curated")
    glue.delete_database(Name=database)
    table.delete()
    table.wait_until_not_exists()
    s3.delete_bucket(Bucket=bucket)
    save(evidence / "recovery-cleanup.json", {"bucket_deleted": bucket, "ledger_deleted": table_name, "database_deleted": database})
    print("Recovery evidence:", evidence, flush=True)


if __name__ == "__main__":
    main()
