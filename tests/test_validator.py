import tempfile
import unittest
from pathlib import Path

from src.validator import validate_sales_csv


PROJECT_ROOT = Path(__file__).resolve().parents[1]

HEADER = (
    "sale_id,sale_date,branch_id,product_id,"
    "quantity,unit_price_idr\n"
)

VALID_ROW = "S001,2026-11-01,JKT,P001,2,50000\n"
SOURCE_KEY = "incoming/JKT/2026-11-01/batch-001.csv"


class ValidatorTests(unittest.TestCase):
    def setUp(self):
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        self.file_path = Path(temporary_directory.name) / "sales.csv"

    def validate_text(self, content):
        self.file_path.write_text(content, encoding="utf-8")
        return validate_sales_csv(self.file_path, SOURCE_KEY)

    def test_valid_fixtures_match_expected_totals(self):
        results = []

        for relative_path in (
            "JKT/2026-11-01/batch-001.csv",
            "BDG/2026-11-02/batch-001.csv",
        ):
            result = validate_sales_csv(
                PROJECT_ROOT / "fixtures" / relative_path,
                f"incoming/{relative_path}",
            )

            self.assertEqual(result["status"], "ACCEPTED")
            results.append(result)

        rows = [
            row
            for result in results
            for row in result["rows"]
        ]

        self.assertEqual(len(rows), 4)
        self.assertEqual(sum(row["quantity"] for row in rows), 7)
        self.assertEqual(
            sum(row["revenue_idr"] for row in rows),
            450000,
        )
        self.assertEqual(
            [result["revenue_idr"] for result in results],
            [250000, 200000],
        )

    def test_invalid_fixture_is_rejected(self):
        result = validate_sales_csv(
            PROJECT_ROOT / "fixtures/JKT/2026-11-01/invalid-001.csv",
            "incoming/JKT/2026-11-01/invalid-001.csv",
        )

        self.assertEqual(result["status"], "REJECTED")
        self.assertEqual(result["rows"], [])
        self.assertEqual(result["revenue_idr"], 0)
        self.assertIn(
            {"line": 2, "reason": "quantity must be at least 1."},
            result["errors"],
        )

    def test_incorrect_header_is_rejected(self):
        result = self.validate_text(
            HEADER.replace("sale_id", "sales_id") + VALID_ROW
        )

        self.assertEqual(result["status"], "REJECTED")
        self.assertEqual(result["errors"][0]["line"], 1)

    def test_duplicate_sale_ids_are_rejected(self):
        result = self.validate_text(HEADER + VALID_ROW + VALID_ROW)

        self.assertEqual(result["status"], "REJECTED")
        self.assertEqual(result["rows"], [])
        self.assertIn(
            {
                "line": 3,
                "reason": "sale_id is duplicated within this file.",
            },
            result["errors"],
        )

    def test_invalid_values_reject_the_entire_file(self):
        invalid_rows = [
            "S002,2026-11-01,JKT,P002,0,50000",
            "S002,2026-11-01,JKT,P002,two,50000",
            "S002,2026-11-01,JKT,P002,1,-50000",
            "S002,2026-11-01,JKT,P002,1,1.5",
            "S002,2026-02-30,JKT,P002,1,50000",
            "S002,2026-11-02,JKT,P002,1,50000",
            "S002,2026-11-01,BDG,P002,1,50000",
            "S002,2026-11-01,JKT,,1,50000",
            "bad id,2026-11-01,JKT,P002,1,50000",
        ]

        for invalid_row in invalid_rows:
            with self.subTest(row=invalid_row):
                result = self.validate_text(
                    HEADER + VALID_ROW + invalid_row + "\n"
                )

                self.assertEqual(result["status"], "REJECTED")
                self.assertEqual(result["rows"], [])
                self.assertEqual(result["row_count"], 0)
                self.assertTrue(result["errors"])
                self.assertTrue(
                    all(error["line"] == 3 for error in result["errors"])
                )

    def test_incorrect_column_count_is_rejected(self):
        result = self.validate_text(
            HEADER + "S001,2026-11-01,JKT,P001,2\n"
        )

        self.assertEqual(result["status"], "REJECTED")

    def test_repeated_validation_produces_identical_results(self):
        self.file_path.write_text(
            HEADER + VALID_ROW,
            encoding="utf-8",
        )

        first = validate_sales_csv(self.file_path, SOURCE_KEY)
        second = validate_sales_csv(self.file_path, SOURCE_KEY)

        self.assertEqual(first["status"], "ACCEPTED")
        self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()