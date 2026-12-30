# NusaData operations runbook

## Ingestion failure

1. Inspect `/aws/lambda/nusadata-dev-processor` logs. Match source_id and request_id;
   review status and error_code. File contents and credentials are not logged.
2. REJECTED is a permanent data failure, acknowledged after writing its report.
   Correct data under a new immutable key; do not overwrite an existing raw key.
3. RETRYABLE_FAILURE leaves the SQS message for another attempt. Verify the exact
   raw version, output permissions, ledger access, and remaining Lambda runtime.
4. Check the ProcessingFailure alarm as well as Lambda Errors: partial batch
   failures can occur in otherwise successful Lambda invocations.

## DLQ recovery

Restore the failed dependency/permission first. Inspect the message's bucket,
decoded key and version. Record its receive history and the DLQ count. Use SQS
Start DLQ redrive to the original ingestion queue, then rerun verification.
Do not delete failed messages to make the queue appear healthy. Reprocessing
completed records is safe because the source-version ledger suppresses duplicates.

The scripted demonstration is `python -m scripts.recovery --dlq`. It uses the main
queue's real retention, visibility and redrive settings while output and ledger
state are isolated from the primary analytics table.

## Stuck lease

Read the ledger record consistently. Check status, owner_token and lease_expires_at
(epoch seconds). An IN_PROGRESS claim can be reacquired after its lease expires;
wait for a retry or deliberately re-deliver its original event. Never delete an
ACCEPTED/REJECTED record simply to retry, and never steal an unexpired claim.
The first processed_at is preserved across attempts to keep output deterministic.

## Raw replay

Use `python -m scripts.recovery` for raw replay plus the crash-window test, or
add `--dlq` for the complete recovery demonstration. The script creates a separate
empty bucket, ledger, and Glue database and processes only the two accepted source
versions from `.local/sources.json`. Recovery rows are never registered in the
primary table. Export query evidence before cleaning up recovery resources.

## Interrupted recovery script

Normal failures restore the primary configuration in a finally block. If the
process/computer is terminated, review `.local/recovery-state.json` before uploads:

1. Disable the named event-source mapping and wait for Disabled.
2. Remove only `nusadata-dev-demo-deny` from the recorded processor role, if present.
3. Restore the recorded original environment through Lambda configuration and wait
   for LastUpdateStatus Successful.
4. Remove `nusadata-dev-recovery-access`, then re-enable the mapping.
5. Inspect queued recovery events before allowing them into the primary ledger.
6. Export remaining recovery evidence, then remove only the explicitly named
   recovery bucket, ledger, Glue table/database. Never delete the primary ledger.

## Monitoring

Alarms: DLQ visible >=1; oldest ingestion message age >300 seconds; Lambda Errors
>=1 in 5 minutes; ProcessingFailure >=1 in a minute. EMF uses existing log-write
permissions. Operator must confirm the SNS email subscription. Keep evidence of a
received failure alarm and the subsequent OK/recovery state. Publishing a test
email alone is not proof of an automatically triggered failure alarm.

## Teardown

Export all evidence and note the billing observation interval. Run
`python -m scripts.teardown --confirm-account YOUR_ACCOUNT_ID` only when ready to
remove the demo. The script checks account/bucket boundaries, aborts incomplete
uploads, deletes current/noncurrent versions and delete markers, then invokes
Terraform destroy. After destroy the script verifies the four buckets, function,
event mapping, ledger, Glue database, Athena workgroup, queues, SNS topic, roles,
alarms, log group and Terraform managed resources are absent and saves a local
verification report. Check recovery resources and retained state separately. Keep
encrypted state backups until you have verified cleanup; do not delete other
projects' resources.
If a destroy is interrupted after Terraform outputs are removed, resume using
the same `--evidence` directory containing `deployment-outputs.json`.

The dedicated Athena workgroup uses `force_destroy = true` so teardown can remove
its recorded query executions and saved workgroup objects. Export the query
evidence and disable the deployment gate before starting teardown.
