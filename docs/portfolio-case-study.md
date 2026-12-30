# NusaData: replacing manual sales consolidation with an event-driven pipeline

## Problem

Fictional retail branches export daily CSV sales. Manual consolidation makes it
easy to include the same export twice, overlook invalid data, or report inconsistent
revenue. I built a small AWS demonstration that validates complete exports and
makes accepted sales queryable with SQL.

## Design decisions

S3 preserves raw source versions for audit and replay. Only incoming CSV uploads
notify a Standard SQS queue, which buffers processing and routes repeated failures
to a dead-letter queue. Lambda validates each complete file before publishing
JSONL under date/branch partitions. Invalid files produce a reason report instead.

A DynamoDB ledger identifies each exact source version. Conditional writes and
expiring processing leases coordinate attempts; deterministic output keys and a
stable timestamp make retries converge after crashes. This is deliberately not a
cross-service transaction: the output can exist briefly before ledger completion.

The Glue schema is explicit, avoiding a crawler and ETL job for this small workload.
Athena uses a dedicated workgroup with encrypted query results and a per-query scan
cutoff. IAM separates branch uploads, processing, and analyst access. Terraform
records the deployed settings; Python scripts reproduce operational checks.

## Measured baseline

Live AWS verification accepted two files and rejected one negative-quantity file.
The curated table contained 4 rows, 7 units and IDR 450,000 revenue. JKT contributed
250,000 and BDG contributed 200,000. Re-delivering an accepted source version left
the output-object count and all SQL totals unchanged.

An initial unfiltered totals query scanned 873 bytes, with 608 ms engine execution
and 724 ms total execution. The date-filtered query scanned 437 bytes and returned
JKT's 250,000 revenue. These are tiny files; the smaller scan does not establish a
meaningful billing reduction. Query IDs, exported results and statistics are kept
as local evidence.

Live requests proved the uploader cannot read curated objects or upload to another
branch, the analyst cannot read raw versions, anonymous bucket listing is denied
for all four buckets, and raw overwrites fail. The analyst successfully ran the
required SQL using its own assumed role.

## Recovery and operations

The recovery script temporarily points the processor at a separate empty bucket
and ledger and validates raw replay through a separate Glue database. It also
injects a crash after output write and can deny curated writes until the real queue
redrives to its DLQ. Live replay and crash recovery passed; the denial produced
five AccessDenied attempts before DLQ arrival. Restoring permissions and redriving
completed the source. The primary environment was restored, temporary resources
were removed, and primary totals remained unchanged. See session-results.md for
the evidence and remaining verification limits.

Structured logs identify sources and requests without logging CSV contents.
CloudWatch watches queue backlog, DLQ messages, Lambda errors and explicitly
reported partial-processing failures. SNS delivers operator alarms after email
subscription confirmation.

On 30 December 2026, a GitHub-hosted runner authenticated through repository-bound
OIDC and deployed the existing Terraform-managed environment. A second clean-runner
test used empty application state, provisioned 49 resources, ingested all fixture
files and reproduced the original SQL results. All 49 resources and the temporary
CI bootstrap were subsequently removed, with independent AWS verification recorded
in session-results.md. The deployment workflow remains available for future use.

## Limitations and next improvement

This is a synthetic portfolio lab, not production-proven infrastructure. It
deduplicates source versions rather than reconciling sale IDs across different
exports. Operators must maintain immutable raw keys and disjoint sales exports.
Deployment access remains privileged because it manages project IAM resources.
Actual credits consumed and cash charged need a stated observation period after
billing data becomes available.

My next improvement would be to benchmark Parquet against JSONL using a larger
synthetic dataset, report the measured scan and execution differences, and then
decide whether the conversion complexity is justified.
