import unittest

import boto3
from moto import mock_aws

from src.ledger import (
    ClaimBusyError,
    ClaimLostError,
    claim_source,
    complete_source,
)


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.mock = mock_aws()
        self.mock.start()
        self.addCleanup(self.mock.stop)

        # Explicit fake credentials keep tests independent of your AWS login.
        dynamodb = boto3.resource(
            "dynamodb",
            region_name="ap-southeast-2",
            aws_access_key_id="testing",
            aws_secret_access_key="testing",
            aws_session_token="testing",
        )

        self.table = dynamodb.create_table(
            TableName="test-ledger",
            KeySchema=[
                {"AttributeName": "source_id", "KeyType": "HASH"}
            ],
            AttributeDefinitions=[
                {"AttributeName": "source_id", "AttributeType": "S"}
            ],
            BillingMode="PAY_PER_REQUEST",
        )

    def claim(self, now=1000):
        return claim_source(
            table=self.table,
            source_id="test-source",
            source_bucket="test-raw",
            source_key="incoming/JKT/2026-11-01/batch-001.csv",
            source_version_id="version-1",
            now_epoch=now,
            lease_seconds=90,
        )

    def complete(self, owner, now=1010, status="ACCEPTED"):
        return complete_source(
            table=self.table,
            source_id="test-source",
            owner_token=owner,
            status=status,
            row_count=2 if status == "ACCEPTED" else 0,
            revenue_idr=250000 if status == "ACCEPTED" else 0,
            output_bucket="test-output",
            output_keys=["test-output-key"],
            now_epoch=now,
        )

    def test_new_source_can_be_claimed(self):
        result = self.claim()

        self.assertEqual(result["outcome"], "CLAIMED")
        self.assertEqual(result["item"]["status"], "IN_PROGRESS")
        self.assertEqual(result["item"]["lease_expires_at"], 1090)
        self.assertTrue(result["item"]["owner_token"])

    def test_active_claim_blocks_another_attempt(self):
        self.claim(now=1000)

        with self.assertRaises(ClaimBusyError):
            self.claim(now=1089)

    def test_expired_claim_can_be_recovered(self):
        first = self.claim(now=1000)
        recovered = self.claim(now=1090)

        self.assertEqual(recovered["outcome"], "CLAIMED")
        self.assertNotEqual(
            first["item"]["owner_token"],
            recovered["item"]["owner_token"],
        )
        self.assertEqual(
            first["item"]["processed_at"],
            recovered["item"]["processed_at"],
        )
        self.assertEqual(
            recovered["item"]["lease_expires_at"],
            1180,
        )

    def test_owner_can_complete_and_delivery_becomes_duplicate(self):
        claim = self.claim()
        completed = self.complete(claim["item"]["owner_token"])

        self.assertEqual(completed["status"], "ACCEPTED")
        self.assertEqual(completed["row_count"], 2)
        self.assertEqual(completed["revenue_idr"], 250000)
        self.assertNotIn("owner_token", completed)
        self.assertNotIn("lease_expires_at", completed)

        duplicate = self.claim(now=2000)

        self.assertEqual(duplicate["outcome"], "DUPLICATE")
        self.assertEqual(duplicate["item"]["status"], "ACCEPTED")

    def test_wrong_owner_cannot_complete(self):
        self.claim()

        with self.assertRaises(ClaimLostError):
            self.complete("wrong-owner")

    def test_expired_owner_cannot_complete(self):
        claim = self.claim(now=1000)

        with self.assertRaises(ClaimLostError):
            self.complete(
                claim["item"]["owner_token"],
                now=1090,
            )

    def test_previous_owner_cannot_complete_after_takeover(self):
        first = self.claim(now=1000)
        recovered = self.claim(now=1090)

        with self.assertRaises(ClaimLostError):
            self.complete(
                first["item"]["owner_token"],
                now=1100,
            )

        completed = self.complete(
            recovered["item"]["owner_token"],
            now=1100,
        )

        self.assertEqual(completed["status"], "ACCEPTED")

    def test_rejected_source_also_becomes_duplicate(self):
        claim = self.claim()
        completed = self.complete(
            claim["item"]["owner_token"],
            status="REJECTED",
        )

        self.assertEqual(completed["row_count"], 0)
        self.assertEqual(completed["revenue_idr"], 0)
        self.assertEqual(
            self.claim(now=2000)["outcome"],
            "DUPLICATE",
        )


if __name__ == "__main__":
    unittest.main()