from datetime import datetime, timezone
from uuid import uuid4

from botocore.exceptions import ClientError


class ClaimBusyError(Exception):
    """Another processing attempt owns the claim."""


def claim_source(
    table,
    source_id,
    source_bucket,
    source_key,
    source_version_id,
    now_epoch,
    lease_seconds=90,
):
    """Claim a new source or recover an expired processing claim."""
    if lease_seconds <= 0:
        raise ValueError("Lease duration must be positive.")

    owner_token = str(uuid4())
    timestamp = datetime.fromtimestamp(
        now_epoch,
        tz=timezone.utc,
    ).isoformat()

    try:
        response = table.update_item(
            Key={"source_id": source_id},
            UpdateExpression=(
                "SET #status = :processing, "
                "owner_token = :owner, "
                "lease_expires_at = :expiry, "
                "source_bucket = :bucket, "
                "source_key = :key, "
                "source_version_id = :version, "
                "processing_version = :processing_version, "
                "updated_at = :timestamp, "
                "processed_at = if_not_exists(processed_at, :timestamp)"
            ),
            ConditionExpression=(
                "attribute_not_exists(source_id) OR "
                "(#status = :processing AND lease_expires_at <= :now)"
            ),
            ExpressionAttributeNames={
                "#status": "status",
            },
            ExpressionAttributeValues={
                ":processing": "IN_PROGRESS",
                ":owner": owner_token,
                ":expiry": now_epoch + lease_seconds,
                ":bucket": source_bucket,
                ":key": source_key,
                ":version": source_version_id,
                ":processing_version": "1",
                ":timestamp": timestamp,
                ":now": now_epoch,
            },
            ReturnValues="ALL_NEW",
        )

        return {
            "outcome": "CLAIMED",
            "item": response["Attributes"],
        }

    except ClientError as error:
        code = error.response["Error"]["Code"]

        if code != "ConditionalCheckFailedException":
            raise

        response = table.get_item(
            Key={"source_id": source_id},
            ConsistentRead=True,
        )
        item = response.get("Item", {})

        if item.get("status") in ("ACCEPTED", "REJECTED"):
            return {
                "outcome": "DUPLICATE",
                "item": item,
            }

        raise ClaimBusyError(
            f"Source {source_id} is busy; retry later."
        ) from error


class ClaimLostError(Exception):
    """This attempt no longer owns an active claim."""


def complete_source(
    table,
    source_id,
    owner_token,
    status,
    row_count,
    revenue_idr,
    output_bucket,
    output_keys,
    now_epoch,
):
    """Complete processing only while this attempt owns the lease."""
    if status not in ("ACCEPTED", "REJECTED"):
        raise ValueError("Completion status must be ACCEPTED or REJECTED.")

    if row_count < 0 or revenue_idr < 0:
        raise ValueError("Row count and revenue cannot be negative.")

    if status == "REJECTED" and (row_count != 0 or revenue_idr != 0):
        raise ValueError("Rejected files must contribute zero rows and revenue.")

    if not output_bucket or not output_keys:
        raise ValueError("An output bucket and output keys are required.")

    timestamp = datetime.fromtimestamp(
        now_epoch,
        tz=timezone.utc,
    ).isoformat()

    try:
        response = table.update_item(
            Key={"source_id": source_id},
            UpdateExpression=(
                "SET #status = :status, "
                "row_count = :rows, "
                "revenue_idr = :revenue, "
                "output_bucket = :bucket, "
                "output_keys = :keys, "
                "completed_at = :timestamp, "
                "updated_at = :timestamp "
                "REMOVE owner_token, lease_expires_at"
            ),
            ConditionExpression=(
                "#status = :processing AND "
                "owner_token = :owner AND "
                "lease_expires_at > :now"
            ),
            ExpressionAttributeNames={
                "#status": "status",
            },
            ExpressionAttributeValues={
                ":status": status,
                ":processing": "IN_PROGRESS",
                ":owner": owner_token,
                ":rows": row_count,
                ":revenue": revenue_idr,
                ":bucket": output_bucket,
                ":keys": output_keys,
                ":timestamp": timestamp,
                ":now": now_epoch,
            },
            ReturnValues="ALL_NEW",
        )

        return response["Attributes"]

    except ClientError as error:
        code = error.response["Error"]["Code"]

        if code != "ConditionalCheckFailedException":
            raise

        raise ClaimLostError(
            f"Source {source_id} no longer belongs to this attempt."
        ) from error