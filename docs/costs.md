# Cost record

Account screenshot supplied during setup showed a Free account plan with USD 100
credit remaining and USD 0 current-month cost. This is a setup observation, not a
final NusaData spend measurement or a guarantee of zero usage cost.

An account-wide Cost Explorer request during this session returned the interval
2026-11-01 through 2026-11-04 exclusive. November 3 showed USD 0.0000485 Usage and
USD -0.0000485 Credit; these are estimated account-level entries from before the
current live test interval. They do not measure November 4's deployment/recovery
usage, establish project attribution, or prove the final cash charged.

The later account-wide Cost Explorer export on 29 December 2026 covers the
55 complete UTC dates from 4 November through 28 December. Account-wide usage
was offset by credits, with twenty-eight daily entries marked estimated. The
account also contained unrelated workloads. Across the entire account, recorded
usage for S3 was approximately USD 0.001437, Athena USD 0.000800, and DynamoDB
USD 0.000020. Cost Explorer itself recorded USD 0.010000.

The Project tag returned no attributed values and AWS denied access to cost
allocation tags for this linked account. NusaData-specific charges and final
invoiced cash charged therefore cannot be determined from this export. The raw
daily and service-level exports are retained locally under `evidence/final-billing/`.

A follow-up export on 30 December extends the observation through 29 December
(56 completed UTC dates; 29 estimated). Account-wide usage was again offset by
credits. This export is stored under `evidence/billing-through-dec29/`. Usage from
30 December's fresh deployment and cleanup cannot be finalized from this snapshot;
the UTC day was still incomplete.

Run `python -m scripts.manage cost --start 2026-11-04 --end YYYY-MM-DD` after
usage has appeared in AWS Billing. The end date is exclusive and UTC. The command
also works after Terraform teardown and defaults to the current month when dates
are omitted. It stores account-wide daily UnblendedCost grouped by record type where
available. Cost Explorer may be unavailable, delayed, or contain other workloads;
review the billing console and distinguish NusaData from unrelated usage.

For the final portfolio, record:

- Observation start/end, Region, fixture count, Lambda executions and durations.
- Estimated service usage cost before credits.
- Actual service usage cost, credits consumed, and cash charged as separate values.
- Any costs excluded from the project measurement and billing-data delay.

Keep data under 10 MiB and use bounded checks. Four CloudWatch alarms, custom
metrics, logs, queries, and service requests can consume credits. Budget alerts are
notifications, not universal spending stops. The Athena 10 MiB cutoff limits each
query's scan, not total account charges. Teardown removes recurring resources;
usage already incurred remains part of the observation interval.
