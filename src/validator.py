import csv
import io
import re
from datetime import date
from pathlib import Path


EXPECTED_COLUMNS = [
    "sale_id",
    "sale_date",
    "branch_id",
    "product_id",
    "quantity",
    "unit_price_idr",
]

MAX_FILE_BYTES = 1024 * 1024
MAX_ROWS = 1000

ID_PATTERN = re.compile(r"[A-Za-z0-9-]+")
INTEGER_PATTERN = re.compile(r"-?[0-9]+")
SOURCE_KEY_PATTERN = re.compile(
    r"incoming/(?P<branch>JKT|BDG)/"
    r"(?P<date>[0-9]{4}-[0-9]{2}-[0-9]{2})/"
    r"[^/]+\.csv"
)


def is_valid_date(value):
    """Require an actual calendar date in YYYY-MM-DD format."""
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return False

    try:
        date.fromisoformat(value)
        return True
    except ValueError:
        return False


def rejected(errors):
    """Rejected files must expose no accepted rows."""
    return {
        "status": "REJECTED",
        "row_count": 0,
        "revenue_idr": 0,
        "rows": [],
        "errors": errors,
    }


def validate_sales_csv(file_path, source_key):
    """Read a bounded local file and validate its contents."""
    with Path(file_path).open("rb") as file:
        content = file.read(MAX_FILE_BYTES + 1)
    return validate_sales_bytes(content, source_key)


def validate_sales_bytes(content, source_key):
    """
    Validate a local file against its intended S3 object key.

    Example source key:
    incoming/JKT/2026-11-01/batch-001.csv
    """
    source_match = SOURCE_KEY_PATTERN.fullmatch(source_key)

    if not source_match:
        return rejected([
            {"line": None, "reason": "Invalid source-key format."}
        ])

    expected_branch = source_match.group("branch")
    expected_date = source_match.group("date")

    if not is_valid_date(expected_date):
        return rejected([
            {"line": None, "reason": "Invalid date in source key."}
        ])

    if len(content) > MAX_FILE_BYTES:
        return rejected([
            {"line": None, "reason": "File exceeds 1 MiB."}
        ])

    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        return rejected([
            {"line": None, "reason": "File must use UTF-8 encoding."}
        ])

    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    errors = []
    rows = []
    seen_sale_ids = set()

    try:
        header = next(reader, None)

        if header != EXPECTED_COLUMNS:
            return rejected([
                {
                    "line": 1,
                    "reason": "Header names or column order are incorrect.",
                }
            ])

        record_count = 0

        while True:
            # Capture the starting physical line, including multiline records.
            line_number = reader.line_num + 1
            values = next(reader, None)

            if values is None:
                break

            record_count += 1

            if record_count > MAX_ROWS:
                errors.append({
                    "line": line_number,
                    "reason": "File exceeds 1,000 data rows.",
                })
                break

            if len(values) != len(EXPECTED_COLUMNS):
                errors.append({
                    "line": line_number,
                    "reason": "Row must contain exactly six columns.",
                })
                continue

            row = dict(zip(EXPECTED_COLUMNS, values))
            row_errors = []

            for field in ("sale_id", "product_id"):
                if not ID_PATTERN.fullmatch(row[field]):
                    row_errors.append(
                        f"{field} must contain letters, digits, or hyphens."
                    )

            if row["sale_id"] in seen_sale_ids:
                row_errors.append("sale_id is duplicated within this file.")

            seen_sale_ids.add(row["sale_id"])

            if not is_valid_date(row["sale_date"]):
                row_errors.append("sale_date must be a valid YYYY-MM-DD date.")
            elif row["sale_date"] != expected_date:
                row_errors.append("sale_date does not match the source key.")

            if row["branch_id"] not in ("JKT", "BDG"):
                row_errors.append("branch_id must be JKT or BDG.")
            elif row["branch_id"] != expected_branch:
                row_errors.append("branch_id does not match the source key.")

            for field, minimum in (
                ("quantity", 1),
                ("unit_price_idr", 0),
            ):
                value = row[field]

                try:
                    if not INTEGER_PATTERN.fullmatch(value):
                        raise ValueError

                    number = int(value)
                except ValueError:
                    row_errors.append(f"{field} must be an integer.")
                    continue

                if number < minimum:
                    row_errors.append(
                        f"{field} must be at least {minimum}."
                    )

                row[field] = number

            if row_errors:
                errors.extend(
                    {"line": line_number, "reason": reason}
                    for reason in row_errors
                )
                continue

            row["revenue_idr"] = (
                row["quantity"] * row["unit_price_idr"]
            )
            rows.append(row)

    except csv.Error as error:
        return rejected([
            {
                "line": reader.line_num,
                "reason": f"Malformed CSV: {error}",
            }
        ])

    # Project choice: reject files containing only a header.
    if record_count == 0:
        errors.append({
            "line": 1,
            "reason": "File must contain at least one sales record.",
        })

    if errors:
        return rejected(errors)

    return {
        "status": "ACCEPTED",
        "row_count": len(rows),
        "revenue_idr": sum(row["revenue_idr"] for row in rows),
        "rows": rows,
        "errors": [],
    }

if __name__ == "__main__":
    import json

    result = validate_sales_csv(
        file_path="fixtures/JKT/2026-11-01/batch-001.csv",
        source_key="incoming/JKT/2026-11-01/batch-001.csv",
    )

    print(json.dumps(result, indent=2))
