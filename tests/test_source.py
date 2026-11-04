import unittest
from pathlib import Path

import boto3
from botocore.exceptions import ClientError
from moto import mock_aws

from src.source import validate_s3_source
from src.validator import MAX_FILE_BYTES


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SOURCE_KEY = "incoming/JKT/2026-11-01/batch-001.csv"


class SourceTests(unittest.TestCase):
    def setUp(self):
        self.mock = mock_aws()
        self.mock.start()
        self.addCleanup(self.mock.stop)

        self.s3 = boto3.client(
            "s3",
            region_name="ap-southeast-2",
            aws_access_key_id="testing",
            aws_secret_access_key="testing",
            aws_session_token="testing",
        )

        self.bucket = "nusadata-test-raw"

        self.s3.create_bucket(
            Bucket=self.bucket,
            CreateBucketConfiguration={
                "LocationConstraint": "ap-southeast-2"
            },
        )

        self.s3.put_bucket_versioning(
            Bucket=self.bucket,
            VersioningConfiguration={"Status": "Enabled"},
        )

    def upload(self, content):
        response = self.s3.put_object(
            Bucket=self.bucket,
            Key=SOURCE_KEY,
            Body=content,
        )
        return response["VersionId"]

    def read(self, version_id):
        return validate_s3_source(
            s3_client=self.s3,
            source_bucket=self.bucket,
            source_key=SOURCE_KEY,
            source_version_id=version_id,
        )

    def fixture_bytes(self, filename):
        return (
            PROJECT_ROOT
            / "fixtures"
            / "JKT"
            / "2026-11-01"
            / filename
        ).read_bytes()

    def test_reads_requested_version_instead_of_latest(self):
        original_version = self.upload(
            self.fixture_bytes("batch-001.csv")
        )

        # Deliberately overwrite only in this simulation to prove
        # that the reader still fetches the requested older version.
        newer_version = self.upload(
            self.fixture_bytes("invalid-001.csv")
        )

        self.assertNotEqual(original_version, newer_version)

        result = self.read(original_version)

        self.assertEqual(result["status"], "ACCEPTED")
        self.assertEqual(result["row_count"], 2)
        self.assertEqual(result["revenue_idr"], 250000)

    def test_invalid_csv_returns_rejection(self):
        version_id = self.upload(
            self.fixture_bytes("invalid-001.csv")
        )

        result = self.read(version_id)

        self.assertEqual(result["status"], "REJECTED")
        self.assertEqual(result["rows"], [])
        self.assertIn(
            {"line": 2, "reason": "quantity must be at least 1."},
            result["errors"],
        )

    def test_oversized_file_returns_rejection(self):
        version_id = self.upload(
            b"x" * (MAX_FILE_BYTES + 1)
        )

        result = self.read(version_id)

        self.assertEqual(result["status"], "REJECTED")
        self.assertIn(
            {"line": None, "reason": "File exceeds 1 MiB."},
            result["errors"],
        )

    def test_s3_failure_raises_instead_of_rejecting_csv(self):
        version_id = self.upload(
            self.fixture_bytes("batch-001.csv")
        )

        self.s3.delete_object(
            Bucket=self.bucket,
            Key=SOURCE_KEY,
            VersionId=version_id,
        )

        with self.assertRaises(ClientError):
            self.read(version_id)


if __name__ == "__main__":
    unittest.main()