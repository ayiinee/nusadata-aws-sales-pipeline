# NusaData: retail sales ingestion on AWS

Independent portfolio lab using synthetic sales. Branch CSV uploads become validated,
partitioned JSONL that analysts query with Athena. This is a demonstration workload,
not a production-proven service.

**Portfolio verification complete.** All 12 verification scenarios passed, including
clean-runner AWS provisioning and final teardown. The application and temporary CI
bootstrap resources were removed on 30 December 2026. See the
[verification results](docs/session-results.md), [existing-state CI deployment](https://github.com/ayiinee/nusadata-aws-sales-pipeline/actions/runs/52709767738),
and [fresh deployment](https://github.com/ayiinee/nusadata-aws-sales-pipeline/actions/runs/52711590390).

## Architecture

```mermaid
flowchart LR
  U[Branch uploader role] -->|Create-only CSV upload| R[S3 raw: versioned]
  R -->|incoming/ + .csv| Q[SQS Standard]
  Q --> L[Lambda: Python 3.13]
  Q -->|Repeated failure| D[Dead-letter queue]
  L <--> DB[DynamoDB lease + processing ledger]
  L --> C[S3 curated: partitioned JSONL]
  L --> X[S3 quarantine: rejection reports]
  C --> G[Glue explicit schema]
  G --> A[Athena workgroup]
  A --> O[S3 query results: 7-day expiration]
  L --> CW[CloudWatch logs + failure metric]
  Q --> CW
  D --> CW
  CW --> SNS[SNS operator email]
```

Four private data buckets require TLS, disable ACLs, and use SSE-S3. Raw objects
are versioned. The raw policy requires `If-None-Match: *` on `incoming/` writes;
uploader roles cannot delete objects. Corrections must use new immutable keys.
An administrative deletion could permit reuse of a key, so operator procedures
also prohibit deleting/reusing incoming keys while the environment is live.

Source identity is SHA-256 of the JSON tuple `[bucket, key, version_id]`. A
conditional DynamoDB claim provides a 90-second lease. Accepted/rejected records
are retained; expired leases are recovered by the next attempt. Each output key
and the initial processing timestamp are stable across retries. S3 and DynamoDB
are not transactional: output may exist while a ledger record is IN_PROGRESS,
but retries converge without adding another logical output object.

## Prerequisites and setup

- Python 3.13, Terraform 1.17.1, AWS CLI v2 with temporary credentials.
- The existing project is in `ap-southeast-2`. Confirm the assigned Region in
  AWS Settings; changing Region later requires reviewing all infrastructure.
- IAM deployment access for this project's S3, SQS, Lambda, DynamoDB, Glue,
  Athena, CloudWatch, SNS and IAM resources, including passing the processor role.
- Check account plan, service access, remaining credits, and billing before use.

```powershell
aws login --profile nusatix-login
aws configure set credential_process "aws configure export-credentials --profile nusatix-login --format process" --profile nusatix-dev
aws configure set region ap-southeast-2 --profile nusatix-dev
python -m pip install -r requirements-dev.txt
python -m scripts.configure --ops-email YOUR_EMAIL
python -m unittest discover -s tests -v
python -m scripts.deploy --apply
```

The configure command writes an ignored `infrastructure/local.auto.tfvars.json`.
Never commit credentials, state, plan files, local settings, or unreviewed evidence.
Keep `.terraform.lock.hcl` in version control. Packaging pins all runtime
dependencies in `requirements-lambda.txt`; build staging stays under `build/`.

## Ingest and verify

```powershell
python -m scripts.manage upload
python -m scripts.manage verify
python -m scripts.manage security
python -m scripts.manage duplicate
python -m scripts.manage monitoring
```

Upload assumes the appropriate branch role and uses exact fixture keys. Existing
objects are compared and their versions reused, so deployment does not add new
source versions or sales rows. Conflicting content stops the upload. Partition
registration is repeatable and explicitly separate from ingestion.

Expected: 2 ACCEPTED files, 1 REJECTED file, 4 rows, 7 units, IDR 450,000.
JKT/date 2026-11-01: 250,000. BDG/date 2026-11-02: 200,000.
P001: 5 units and 175,000 revenue. SQL, query IDs, exported rows, engine duration,
and bytes scanned are saved under ignored `evidence/`. Local source-version
manifests are under ignored `.local/`.

The workgroup enforces encrypted results, metrics, and a 10 MiB scan cutoff per
query. This is a query control, not an account-wide spending cap. The verification
script measures filtered and unfiltered scans; use actual numbers when discussing
partition benefits. Tiny files and minimum query billing limit cost comparisons.

## Recovery and operations

```powershell
python -m scripts.recovery --dlq
python -m scripts.manage verify
python -m scripts.manage monitoring
python -m scripts.manage cost
```

Recovery temporarily pauses the main queue mapping and reconfigures the processor
to a separate empty recovery bucket and ledger. It verifies raw-version replay
through a separate Glue database, injects a crash after output write, and optionally
denies writes until real retries reach the DLQ. It restores permissions and
configuration, redrives the message, and removes only the recovery resources after
exporting evidence. With the required visibility/receive settings, DLQ testing can
take 15-20 minutes. Do not upload new files during this maintenance window.

Read [the runbook](docs/runbook.md), [verification status](docs/verification.md),
[CI setup](docs/ci-cd.md), and [cost record](docs/costs.md) before presenting results.
See [live session results](docs/session-results.md) for completed checks, and the
[learning guide](docs/learning-guide.md) for the meaning of each configuration file.
SNS subscription confirmation and evidence of an actual received notification
require the operator to use their mailbox.

## Cleanup

Export evidence first. When you are finished reviewing the deployed demo:

```powershell
python -m scripts.teardown --confirm-account YOUR_ACCOUNT_ID
```

This empties only the four Terraform-output buckets, including versions, delete
markers, and incomplete multipart uploads, then runs interactive Terraform destroy.
The environment is kept deployed until you explicitly run cleanup. Check retained
recovery resources, logs, query results, and deployment state afterward.

## Limitations

- Duplicate delivery protection is per source version; cross-file sale-ID
  reconciliation is not implemented. Exports must cover disjoint sales.
- Baseline files are at most 1 MiB and 1,000 rows; header-only files are rejected.
- No VPC, website, EC2, NAT Gateway, Glue ETL job, or crawler is needed.
- The temporary project owner role is broader than the application roles. CI
  deployment permissions must be reviewed before enabling a GitHub workflow.
- Live cloud evidence and local simulations are recorded separately. Do not claim
  missing tests, notifications, cash charges, or a clean-checkout deployment passed.

## References

- [Lambda SQS partial failures](https://docs.aws.amazon.com/lambda/latest/dg/services-sqs-errorhandling.html)
- [S3 conditional-write enforcement](https://docs.aws.amazon.com/AmazonS3/latest/userguide/conditional-writes-enforce.html)
- [CloudWatch embedded metrics](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/CloudWatch_Embedded_Metric_Format.html)
- [AWS account plans](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html)

The application and infrastructure were developed with Codex assistance. Moto is
used for local AWS simulations; the implementation is not an official AWS solution.
