# Cost record

Account screenshot supplied during setup showed a Free account plan with USD 100
credit remaining and USD 0 current-month cost. This is a setup observation, not a
final NusaData spend measurement or a guarantee of zero usage cost.

An account-wide Cost Explorer request during this session returned the interval
2026-11-01 through 2026-11-04 exclusive. November 3 showed USD 0.0000485 Usage and
USD -0.0000485 Credit; these are estimated account-level entries from before the
current live test interval. They do not measure November 4's deployment/recovery
usage, establish project attribution, or prove the final cash charged. Today's
usage and the final billing observation remain pending.

Run `python -m scripts.manage cost` after usage has appeared in AWS Billing. The
command stores account-wide daily UnblendedCost grouped by record type where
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
