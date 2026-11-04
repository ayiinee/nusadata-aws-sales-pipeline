# How the project pieces fit together

## Configuration versus application code

Terraform `.tf` files describe AWS resources and their settings. Python in `src/`
defines what happens to a sales file. Python in `scripts/` builds, verifies and
operates the demonstration. You can inspect the same Terraform-managed settings in
the GUI; make lasting edits in code so future deployment keeps them consistent.

## The important files

| File | What to learn | Where to inspect in AWS |
|---|---|---|
| infrastructure/main.tf | Region, local profile, common tags | Project Region and resource tags |
| infrastructure/s3.tf | Privacy, encryption, raw versions, immutable uploads | S3 bucket Properties and Permissions |
| infrastructure/sqs.tf | Buffering, visibility timeout, receive count, DLQ | SQS Configuration, Access policy, Redrive |
| infrastructure/dynamodb.tf | On-demand table and partition key | DynamoDB Tables |
| infrastructure/iam.tf | Execution-role trust versus permissions | IAM role Trust relationships and Permissions |
| infrastructure/lambda.tf | Handler, runtime, memory, timeout, environment, queue mapping | Lambda Configuration and Triggers |
| infrastructure/analytics.tf | Explicit schema, partitions, result location, scan control | Glue tables and Athena workgroup |
| infrastructure/access.tf | Different permissions for uploaders and analysts | IAM role policies |
| infrastructure/monitoring.tf | Metrics, alarm conditions, SNS destination | CloudWatch Alarms and SNS subscriptions |

## Follow one file

1. A branch role uploads to its assigned raw prefix with `If-None-Match: *`.
2. S3 preserves a version and sends a notification describing bucket/key/version.
3. SQS stores that notification. Lambda receives an SQS envelope containing it.
4. `handler.py` decodes the key once and calls `processor.py` for each S3 record.
5. `ledger.py` conditionally claims the exact source version with an expiring lease.
6. `source.py` reads the exact version. `validator.py` checks all CSV rows in memory.
7. `transformer.py` builds deterministic JSONL for accepted data. Invalid data gets
   a rejection report instead. Only then is the ledger completed.
8. Successful queue messages are acknowledged. Retryable failures are reported by
   message ID; completed records remain safe when a multi-record message retries.
9. Repeatable partition registration makes date/branch output visible to Athena.

## Three different AWS identities

Your temporary project login runs Terraform and verification commands. The Lambda
execution role is the application's identity; Lambda supplies its temporary
credentials automatically. Uploader/analyst roles are separate restricted identities
used to demonstrate actual allowed and denied operations. None requires embedding
access keys in project code.

## Why the failure metric is separate

Returning `batchItemFailures` is a valid Lambda response. The invocation can succeed
while an SQS message needs retry. Lambda Errors alone can therefore miss processing
failures. The handler writes an embedded ProcessingFailure metric to its logs, and
CloudWatch alarms on that metric separately.

## Read an operational result carefully

- Local simulation passing does not prove AWS IAM restrictions.
- A smaller physical scan does not automatically establish billing savings.
- A confirmed SNS subscription does not prove receipt of a failure notification;
  the operator separately confirmed receipt during this session.
- Infrastructure code and runbooks are not substitutes for live recovery evidence.
- Re-running upload reuses existing fixture versions; it is not a fresh ingestion
  demonstration. Use a fresh, deliberately isolated environment for that recording.

Once recovery is finished, use the README's verification commands to inspect the
system yourself. Avoid new uploads while a maintenance/recovery test has temporarily
reconfigured the main processor.
