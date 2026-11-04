import json
import unittest
from pathlib import Path
from unittest.mock import patch

import boto3
from botocore.exceptions import ClientError
from moto import mock_aws

import src.processor as processor_module
from src.ledger import ClaimBusyError, claim_source
from src.processor import process_source
from src.transformer import make_source_id

PROJECT_ROOT = Path(processor_module.__file__).resolve().parents[1]


class ProcessorTests(unittest.TestCase):
    def setUp(self):
        mock = mock_aws()
        mock.start()
        self.addCleanup(mock.stop)
        session = boto3.Session(
            aws_access_key_id="testing",
            aws_secret_access_key="testing",
            aws_session_token="testing",
            region_name="ap-southeast-2",
        )
        self.s3 = session.client("s3")
        self.raw = "nusadata-test-raw"
        self.curated = "nusadata-test-curated"
        self.quarantine = "nusadata-test-quarantine"
        for bucket in (self.raw, self.curated, self.quarantine):
            self.s3.create_bucket(
                Bucket=bucket,
                CreateBucketConfiguration={"LocationConstraint": "ap-southeast-2"},
            )
        self.s3.put_bucket_versioning(
            Bucket=self.raw,
            VersioningConfiguration={"Status": "Enabled"},
        )
        self.table = session.resource("dynamodb").create_table(
            TableName="test-ledger",
            KeySchema=[{"AttributeName": "source_id", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "source_id", "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST",
        )
        self.now = 1000

    def upload(self, relative_path):
        key = f"incoming/{relative_path}"
        response = self.s3.put_object(
            Bucket=self.raw,
            Key=key,
            Body=(PROJECT_ROOT / "fixtures" / relative_path).read_bytes(),
        )
        return key, response["VersionId"]

    def process(self, source, **kwargs):
        return process_source(
            s3_client=self.s3,
            ledger_table=self.table,
            source_bucket=self.raw,
            source_key=source[0],
            source_version_id=source[1],
            curated_bucket=self.curated,
            quarantine_bucket=self.quarantine,
            clock=lambda: self.now,
            **kwargs,
        )

    def keys(self, bucket):
        response = self.s3.list_objects_v2(Bucket=bucket)
        return sorted(item["Key"] for item in response.get("Contents", []))

    def body(self, bucket, key):
        response = self.s3.get_object(Bucket=bucket, Key=key)
        try:
            return response["Body"].read()
        finally:
            response["Body"].close()

    def item(self, source):
        source_id = make_source_id(self.raw, source[0], source[1])
        return self.table.get_item(
            Key={"source_id": source_id}, ConsistentRead=True
        )["Item"]

    def rows(self):
        return [
            json.loads(line)
            for key in self.keys(self.curated)
            for line in self.body(self.curated, key).decode("utf-8").splitlines()
        ]

    def test_all_fixtures_produce_expected_totals(self):
        results = [
            self.process(self.upload(path))
            for path in (
                "JKT/2026-11-01/batch-001.csv",
                "BDG/2026-11-02/batch-001.csv",
                "JKT/2026-11-01/invalid-001.csv",
            )
        ]
        self.assertEqual(
            [result["status"] for result in results],
            ["ACCEPTED", "ACCEPTED", "REJECTED"],
        )
        rows = self.rows()
        self.assertEqual(len(rows), 4)
        self.assertEqual(sum(row["quantity"] for row in rows), 7)
        self.assertEqual(sum(row["revenue_idr"] for row in rows), 450000)
        self.assertEqual(len(self.keys(self.curated)), 2)
        self.assertEqual(len(self.keys(self.quarantine)), 1)
        statuses = [item["status"] for item in self.table.scan()["Items"]]
        self.assertEqual(statuses.count("ACCEPTED"), 2)
        self.assertEqual(statuses.count("REJECTED"), 1)

    def test_accepted_duplicate_does_not_read_or_write_s3(self):
        source = self.upload("JKT/2026-11-01/batch-001.csv")
        self.process(source)
        before = self.rows()
        with patch.object(self.s3, "get_object") as read:
            with patch.object(self.s3, "put_object") as write:
                result = self.process(source)
                read.assert_not_called()
                write.assert_not_called()
        self.assertEqual(result["status"], "DUPLICATE")
        self.assertEqual(self.rows(), before)
        self.assertEqual(len(self.keys(self.curated)), 1)

    def test_rejection_report_and_duplicate(self):
        source = self.upload("JKT/2026-11-01/invalid-001.csv")
        result = self.process(source)
        report = json.loads(
            self.body(self.quarantine, result["output_keys"][0])
        )
        self.assertEqual(report["source_version_id"], source[1])
        self.assertIn(
            {"line": 2, "reason": "quantity must be at least 1."},
            report["errors"],
        )
        self.assertIn("processed_at", report)
        self.assertIn("processing_version", report)
        self.assertEqual(self.keys(self.curated), [])
        self.assertEqual(self.item(source)["status"], "REJECTED")
        self.assertEqual(self.process(source)["status"], "DUPLICATE")
        self.assertEqual(len(self.keys(self.quarantine)), 1)

    def test_crash_after_output_recovers_without_extra_rows(self):
        source = self.upload("JKT/2026-11-01/batch-001.csv")

        def crash():
            raise RuntimeError("Simulated crash after S3 write")

        with self.assertRaisesRegex(RuntimeError, "Simulated crash"):
            self.process(source, after_output_write=crash)
        original_item = self.item(source)
        self.assertEqual(original_item["status"], "IN_PROGRESS")
        key = self.keys(self.curated)[0]
        original_body = self.body(self.curated, key)
        self.now = 1089
        with self.assertRaises(ClaimBusyError):
            self.process(source)
        self.now = 1090
        self.assertEqual(self.process(source)["status"], "ACCEPTED")
        self.assertEqual(self.keys(self.curated), [key])
        self.assertEqual(self.body(self.curated, key), original_body)
        completed = self.item(source)
        self.assertEqual(completed["status"], "ACCEPTED")
        self.assertEqual(completed["processed_at"], original_item["processed_at"])
        self.assertEqual(self.process(source)["status"], "DUPLICATE")
        self.process(self.upload("BDG/2026-11-02/batch-001.csv"))
        self.process(self.upload("JKT/2026-11-01/invalid-001.csv"))
        rows = self.rows()
        self.assertEqual(len(rows), 4)
        self.assertEqual(sum(row["quantity"] for row in rows), 7)
        self.assertEqual(sum(row["revenue_idr"] for row in rows), 450000)

    def test_rejection_report_recovers_after_output_crash(self):
        source = self.upload("JKT/2026-11-01/invalid-001.csv")
        with self.assertRaises(RuntimeError):
            self.process(source, after_output_write=lambda: self.fail_crash())
        key = self.keys(self.quarantine)[0]
        before = self.body(self.quarantine, key)
        self.now = 1090
        self.assertEqual(self.process(source)["status"], "REJECTED")
        self.assertEqual(self.keys(self.quarantine), [key])
        self.assertEqual(self.body(self.quarantine, key), before)
        self.assertEqual(self.keys(self.curated), [])

    @staticmethod
    def fail_crash():
        raise RuntimeError("Simulated crash")

    def test_output_write_failure_remains_retryable(self):
        source = self.upload("JKT/2026-11-01/batch-001.csv")
        error = ClientError(
            {"Error": {"Code": "AccessDenied", "Message": "Injected denial"}},
            "PutObject",
        )
        with patch.object(self.s3, "put_object", side_effect=error):
            with self.assertRaises(ClientError):
                self.process(source)
        self.assertEqual(self.item(source)["status"], "IN_PROGRESS")
        self.assertEqual(self.keys(self.curated), [])
        self.now = 1090
        self.assertEqual(self.process(source)["status"], "ACCEPTED")
        self.assertEqual(len(self.rows()), 2)

    def test_active_claim_blocks_processing_before_download(self):
        source = self.upload("JKT/2026-11-01/batch-001.csv")
        claim_source(
            table=self.table,
            source_id=make_source_id(self.raw, source[0], source[1]),
            source_bucket=self.raw,
            source_key=source[0],
            source_version_id=source[1],
            now_epoch=self.now,
        )
        with patch.object(self.s3, "get_object") as read:
            with self.assertRaises(ClaimBusyError):
                self.process(source)
            read.assert_not_called()
        self.assertEqual(self.keys(self.curated), [])


if __name__ == "__main__":
    unittest.main()

