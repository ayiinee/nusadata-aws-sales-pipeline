import json
import unittest
from pathlib import Path

from src.transformer import build_curated_output
from src.validator import validate_sales_csv


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SOURCE_KEY = "incoming/JKT/2026-11-01/batch-001.csv"


class TransformerTests(unittest.TestCase):
    def setUp(self):
        self.validation = validate_sales_csv(
            PROJECT_ROOT / "fixtures/JKT/2026-11-01/batch-001.csv",
            SOURCE_KEY,
        )

    def build_output(self, version_id="test-version-1"):
        return build_curated_output(
            validation_result=self.validation,
            source_bucket="test-raw-bucket",
            source_key=SOURCE_KEY,
            source_version_id=version_id,
            processed_at="2026-11-04T00:00:00Z",
        )

    def test_output_contains_valid_jsonl_and_expected_sales(self):
        output = self.build_output()

        records = [
            json.loads(line)
            for line in output["body"].splitlines()
        ]

        self.assertEqual(len(records), 2)
        self.assertEqual(output["row_count"], 2)
        self.assertEqual(output["revenue_idr"], 250000)
        self.assertEqual(
            [record["sale_id"] for record in records],
            ["S001", "S002"],
        )
        self.assertEqual(
            [record["revenue_idr"] for record in records],
            [100000, 150000],
        )

        expected_fields = {
            "sale_id",
            "product_id",
            "quantity",
            "unit_price_idr",
            "revenue_idr",
            "source_id",
            "processed_at",
        }

        for record in records:
            self.assertEqual(set(record), expected_fields)
            self.assertEqual(record["source_id"], output["source_id"])
            self.assertEqual(
                record["processed_at"],
                "2026-11-04T00:00:00Z",
            )

        self.assertEqual(
            output["output_key"],
            "sales/sale_date=2026-11-01/"
            f"branch_id=JKT/{output['source_id']}.jsonl",
        )
        self.assertTrue(output["body"].endswith("\n"))

    def test_retry_produces_identical_output(self):
        first = self.build_output()
        retry = self.build_output()

        self.assertEqual(first, retry)

    def test_different_source_versions_have_different_destinations(self):
        first = self.build_output("test-version-1")
        second = self.build_output("test-version-2")

        self.assertNotEqual(first["source_id"], second["source_id"])
        self.assertNotEqual(first["output_key"], second["output_key"])

    def test_rejected_file_cannot_produce_curated_output(self):
        self.validation = validate_sales_csv(
            PROJECT_ROOT / "fixtures/JKT/2026-11-01/invalid-001.csv",
            "incoming/JKT/2026-11-01/invalid-001.csv",
        )

        self.assertEqual(self.validation["status"], "REJECTED")

        with self.assertRaises(ValueError):
            self.build_output()


if __name__ == "__main__":
    unittest.main()