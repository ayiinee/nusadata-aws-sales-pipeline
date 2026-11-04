import json
import time

from src.ledger import claim_source, complete_source
from src.source import validate_s3_source
from src.transformer import build_curated_output, make_source_id


def process_source(
    s3_client,
    ledger_table,
    source_bucket,
    source_key,
    source_version_id,
    curated_bucket,
    quarantine_bucket,
    clock=time.time,
    after_output_write=None,
):
    """Process one source version; raise on retryable failures."""
    if not source_version_id or source_version_id == "null":
        raise ValueError("A versioned S3 source is required.")

    source_id = make_source_id(
        source_bucket,
        source_key,
        source_version_id,
    )

    claim = claim_source(
        table=ledger_table,
        source_id=source_id,
        source_bucket=source_bucket,
        source_key=source_key,
        source_version_id=source_version_id,
        now_epoch=int(clock()),
    )

    if claim["outcome"] == "DUPLICATE":
        item = claim["item"]

        return {
            "status": "DUPLICATE",
            "source_id": source_id,
            "row_count": int(item.get("row_count", 0)),
            "revenue_idr": int(item.get("revenue_idr", 0)),
        }

    claimed_item = claim["item"]
    processed_at = claimed_item["processed_at"]

    validation = validate_s3_source(
        s3_client=s3_client,
        source_bucket=source_bucket,
        source_key=source_key,
        source_version_id=source_version_id,
    )

    if validation["status"] == "ACCEPTED":
        output = build_curated_output(
            validation_result=validation,
            source_bucket=source_bucket,
            source_key=source_key,
            source_version_id=source_version_id,
            processed_at=processed_at,
        )

        output_bucket = curated_bucket
        output_key = output["output_key"]
        body = output["body"]
        content_type = "application/x-ndjson"

    else:
        output_bucket = quarantine_bucket
        output_key = f"rejected/{source_id}.json"

        report = {
            "source_id": source_id,
            "source_bucket": source_bucket,
            "source_key": source_key,
            "source_version_id": source_version_id,
            "status": "REJECTED",
            "errors": validation["errors"],
            "processed_at": processed_at,
            "processing_version": claimed_item["processing_version"],
        }

        body = json.dumps(
            report,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ) + "\n"

        content_type = "application/json"

    s3_client.put_object(
        Bucket=output_bucket,
        Key=output_key,
        Body=body.encode("utf-8"),
        ContentType=content_type,
    )

    # A test can inject a crash at this exact failure window.
    if after_output_write is not None:
        after_output_write()

    complete_source(
        table=ledger_table,
        source_id=source_id,
        owner_token=claimed_item["owner_token"],
        status=validation["status"],
        row_count=validation["row_count"],
        revenue_idr=validation["revenue_idr"],
        output_bucket=output_bucket,
        output_keys=[output_key],
        now_epoch=int(clock()),
    )

    return {
        "status": validation["status"],
        "source_id": source_id,
        "row_count": validation["row_count"],
        "revenue_idr": validation["revenue_idr"],
        "output_bucket": output_bucket,
        "output_keys": [output_key],
    }