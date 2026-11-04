import hashlib
import json


def make_source_id(bucket, key, version_id):
    """Identify one exact S3 object version."""
    if not all((bucket, key, version_id)):
        raise ValueError("Bucket, key, and version ID are required.")

    identity = json.dumps(
        [bucket, key, version_id],
        separators=(",", ":"),
        ensure_ascii=False,
    )

    return hashlib.sha256(identity.encode("utf-8")).hexdigest()


def build_curated_output(
    validation_result,
    source_bucket,
    source_key,
    source_version_id,
    processed_at,
):
    """Build deterministic JSONL and its destination key."""
    if validation_result["status"] != "ACCEPTED":
        raise ValueError("Only accepted files can produce curated output.")

    rows = validation_result["rows"]

    if not rows:
        raise ValueError("Accepted files must contain sales rows.")

    if not processed_at:
        raise ValueError("A stable processing timestamp is required.")

    source_id = make_source_id(
        source_bucket,
        source_key,
        source_version_id,
    )

    sale_date = rows[0]["sale_date"]
    branch_id = rows[0]["branch_id"]

    output_key = (
        f"sales/sale_date={sale_date}/"
        f"branch_id={branch_id}/{source_id}.jsonl"
    )

    lines = []

    for row in rows:
        # Date and branch belong in the partition path.
        payload = {
            "sale_id": row["sale_id"],
            "product_id": row["product_id"],
            "quantity": row["quantity"],
            "unit_price_idr": row["unit_price_idr"],
            "revenue_idr": row["revenue_idr"],
            "source_id": source_id,
            "processed_at": processed_at,
        }

        lines.append(
            json.dumps(
                payload,
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
            )
        )

    return {
        "source_id": source_id,
        "output_key": output_key,
        "body": "\n".join(lines) + "\n",
        "row_count": len(rows),
        "revenue_idr": sum(row["revenue_idr"] for row in rows),
    }

if __name__ == "__main__":
    from src.validator import validate_sales_csv

    source_key = "incoming/JKT/2026-11-01/batch-001.csv"

    validation = validate_sales_csv(
        "fixtures/JKT/2026-11-01/batch-001.csv",
        source_key,
    )

    output = build_curated_output(
        validation_result=validation,
        source_bucket="local-demo-raw",
        source_key=source_key,
        source_version_id="local-demo-version-1",
        processed_at="2026-11-04T00:00:00Z",
    )

    print("Output key:", output["output_key"])
    print("Rows:", output["row_count"])
    print("Revenue:", output["revenue_idr"])
    print(output["body"], end="")