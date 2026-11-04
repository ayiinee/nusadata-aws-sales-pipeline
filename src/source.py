from contextlib import closing
from src.validator import MAX_FILE_BYTES, validate_sales_bytes


def validate_s3_source(
    s3_client,
    source_bucket,
    source_key,
    source_version_id,
):
    """Read and validate the exact version identified by an event."""
    if not source_version_id or source_version_id == "null":
        raise ValueError("A versioned S3 source is required.")

    response = s3_client.get_object(
        Bucket=source_bucket,
        Key=source_key,
        VersionId=source_version_id,
    )

    with closing(response["Body"]) as stream:
        # One extra byte lets the validator detect oversized files.
        content = stream.read(MAX_FILE_BYTES + 1)

    return validate_sales_bytes(content, source_key)
