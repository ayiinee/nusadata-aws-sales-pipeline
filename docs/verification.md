# Verification record

Local unit/integration simulations: 38 tests passed after adding the SQS handler
and changing S3 validation to operate in memory. This includes 7 processor tests
and 8 handler tests. Moto simulations are not proof of live AWS IAM enforcement.

Live evidence is generated under `evidence/`; status below must be updated from
actual observed results. An expected result is not a completed test.

| ID | Scenario | Required evidence |
|---|---|---|
| 01 | Two valid uploads | ACCEPTED ledger items; query returns 4 rows/7 units/450000 |
| 02 | Invalid upload | REJECTED report with line/reason; no curated contribution |
| 03 | Duplicate event | Unchanged output keys and SQL totals |
| 04 | Crash after output write | IN_PROGRESS lease, identical output bytes after recovery |
| 05 | Deny writes and recover | Failure logs, DLQ arrival, permissions restored, redrive success |
| 06 | Role restrictions | Actual assumed-role allowed/denied API calls |
| 07 | Anonymous access | Unsigned access denied for all four buckets |
| 08 | Partition query | Execution IDs, result rows, duration and measured bytes scanned |
| 09 | Fresh-checkout deployment | Separate checkout + documented prerequisites + verification |
| 10 | Isolated raw replay | Empty recovery state, recovery SQL totals, separate catalog |
| 11 | Alarm delivery | Confirmed subscription, failure email received, alarm recovery |
| 12 | Teardown | Exported evidence; versions, queues, logs, recovery resources removed |

The detailed live outcomes are recorded in [session-results.md](session-results.md).
All twelve scenarios passed. Fresh AWS provisioning was performed from a new
GitHub runner with verified empty application state on 30 December 2026. Final
teardown was confirmed through separate AWS API checks and empty Terraform state.
