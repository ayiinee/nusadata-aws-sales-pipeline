import io
import json
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import Mock, patch

from src.handler import handle_batch


def record(key="incoming/JKT/2026-11-01/batch-001.csv", version="v1", bucket="raw"):
    return {"eventSource": "aws:s3", "eventName": "ObjectCreated:Put", "s3": {
        "bucket": {"name": bucket}, "object": {"key": key, "versionId": version},
    }}


def message(identifier, records):
    return {"messageId": identifier, "body": json.dumps({"Records": records})}


class HandlerTests(unittest.TestCase):
    def setUp(self):
        self.context = SimpleNamespace(aws_request_id="test-request")
        self.config = {"raw_bucket": "raw", "curated_bucket": "curated", "quarantine_bucket": "quarantine"}
        self.output = io.StringIO()
        redirect = redirect_stdout(self.output)
        redirect.__enter__()
        self.addCleanup(redirect.__exit__, None, None, None)

    def run_event(self, messages):
        return handle_batch({"Records": messages}, self.context, Mock(), Mock(), self.config)

    @patch("src.handler.process_source")
    def test_accepts_multiple_s3_records_in_one_message(self, process):
        process.return_value = {"status": "ACCEPTED", "row_count": 2}
        result = self.run_event([message("m1", [record(), record(version="v2")])])
        self.assertEqual(result, {"batchItemFailures": []})
        self.assertEqual(process.call_count, 2)

    @patch("src.handler.process_source")
    def test_decodes_key_exactly_once(self, process):
        process.return_value = {"status": "REJECTED", "row_count": 0}
        self.run_event([message("m1", [record("incoming/JKT/a%2Bb+file.csv")])])
        self.assertEqual(process.call_args.kwargs["source_key"], "incoming/JKT/a+b file.csv")

    @patch("src.handler.process_source")
    def test_returns_only_failed_sqs_message(self, process):
        process.side_effect = [RuntimeError("transient"), {"status": "ACCEPTED", "row_count": 2}]
        result = self.run_event([message("bad", [record()]), message("good", [record(version="v2")])])
        self.assertEqual(result, {"batchItemFailures": [{"itemIdentifier": "bad"}]})
        logs = [json.loads(line) for line in self.output.getvalue().splitlines()]
        self.assertEqual(logs[-1]["ProcessingFailure"], 1)

    @patch("src.handler.process_source")
    def test_continues_remaining_s3_records_after_failure(self, process):
        process.side_effect = [RuntimeError("transient"), {"status": "DUPLICATE", "row_count": 2}]
        result = self.run_event([message("m1", [record(), record(version="v2")])])
        self.assertEqual(process.call_count, 2)
        self.assertEqual(result["batchItemFailures"], [{"itemIdentifier": "m1"}])

    @patch("src.handler.process_source")
    def test_test_notification_is_acknowledged(self, process):
        result = self.run_event([{"messageId": "test", "body": json.dumps({"Event": "s3:TestEvent"})}])
        self.assertEqual(result["batchItemFailures"], [])
        process.assert_not_called()

    def test_malformed_json_remains_retryable(self):
        result = self.run_event([{"messageId": "bad", "body": "not JSON"}])
        self.assertEqual(result["batchItemFailures"], [{"itemIdentifier": "bad"}])

    @patch("src.handler.process_source")
    def test_rejects_other_source_bucket(self, process):
        result = self.run_event([message("bad", [record(bucket="other")])])
        self.assertEqual(result["batchItemFailures"], [{"itemIdentifier": "bad"}])
        process.assert_not_called()

    @patch("src.handler.process_source")
    def test_rejection_is_successfully_acknowledged(self, process):
        process.return_value = {"status": "REJECTED", "row_count": 0}
        self.assertEqual(self.run_event([message("m1", [record()])])["batchItemFailures"], [])


if __name__ == "__main__":
    unittest.main()
