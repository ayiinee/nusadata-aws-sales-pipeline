"""SQS entry point. Only failed SQS messages are returned for retry."""
import json
import os
import time
from urllib.parse import unquote_plus

import boto3

from src.processor import process_source
from src.transformer import make_source_id


def emit_log(context, status, source_id=None, row_count=0, duration_ms=0, error_code=None):
    print(json.dumps({
        "source_id": source_id,
        "request_id": getattr(context, "aws_request_id", "local"),
        "status": status,
        "row_count": row_count,
        "duration_ms": duration_ms,
        "error_code": error_code,
    }))


def failure_metric(count, function_name):
    # CloudWatch extracts this EMF metric from the existing application log.
    print(json.dumps({
        "_aws": {
            "Timestamp": int(time.time() * 1000),
            "CloudWatchMetrics": [{
                "Namespace": "NusaData/Dev",
                "Dimensions": [["FunctionName"]],
                "Metrics": [{"Name": "ProcessingFailure", "Unit": "Count"}],
            }],
        },
        "FunctionName": function_name,
        "ProcessingFailure": count,
    }))


def handle_batch(event, context, s3, table, config):
    failures = []
    for message in event["Records"]:
        message_id = message["messageId"]
        failed = False
        try:
            payload = json.loads(message["body"])
            if payload.get("Event") == "s3:TestEvent":
                emit_log(context, "TEST_EVENT")
                continue
            records = payload["Records"]
            if not isinstance(records, list) or not records:
                raise ValueError("Expected nonempty S3 records")
        except Exception as error:
            emit_log(context, "RETRYABLE_FAILURE", error_code=type(error).__name__)
            failures.append({"itemIdentifier": message_id})
            continue

        for record in records:
            started = time.monotonic()
            source_id = None
            try:
                if record.get("eventSource") != "aws:s3" or not record["eventName"].startswith("ObjectCreated:"):
                    raise ValueError("Unexpected event type")
                bucket = record["s3"]["bucket"]["name"]
                obj = record["s3"]["object"]
                key = unquote_plus(obj["key"])
                version = obj["versionId"]
                if bucket != config["raw_bucket"]:
                    raise ValueError("Unexpected source bucket")
                source_id = make_source_id(bucket, key, version)

                def crash_after_output():
                    if config.get("fault_mode") == "crash_after_output":
                        raise RuntimeError("DEMO_CRASH_AFTER_OUTPUT")

                result = process_source(
                    s3_client=s3, ledger_table=table,
                    source_bucket=bucket, source_key=key, source_version_id=version,
                    curated_bucket=config["curated_bucket"],
                    quarantine_bucket=config["quarantine_bucket"],
                    after_output_write=crash_after_output,
                )
                emit_log(context, result["status"], source_id, result["row_count"],
                         int((time.monotonic() - started) * 1000))
            except Exception as error:
                failed = True
                code = getattr(error, "response", {}).get("Error", {}).get("Code", type(error).__name__)
                emit_log(context, "RETRYABLE_FAILURE", source_id,
                         duration_ms=int((time.monotonic() - started) * 1000), error_code=code)
        if failed:
            failures.append({"itemIdentifier": message_id})
    if failures:
        failure_metric(len(failures), config.get("function_name", "nusadata-dev-processor"))
    return {"batchItemFailures": failures}


def lambda_handler(event, context):
    return handle_batch(event, context, boto3.client("s3"),
                        boto3.resource("dynamodb").Table(os.environ["LEDGER_TABLE"]), {
                            "raw_bucket": os.environ["RAW_BUCKET"],
                            "curated_bucket": os.environ["CURATED_BUCKET"],
                            "quarantine_bucket": os.environ["QUARANTINE_BUCKET"],
                            "function_name": os.environ.get("AWS_LAMBDA_FUNCTION_NAME", "nusadata-dev-processor"),
                            "fault_mode": os.environ.get("DEMO_FAULT_MODE", ""),
                        })
