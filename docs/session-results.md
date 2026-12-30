# Implementation and verification results

Initial live verification was performed on 4 November 2026 (Asia/Jakarta), in
ap-southeast-2. Automated deployment, fresh provisioning and teardown were tested
on 30 December 2026. Temporary recovery resources were removed.

## Milestones 2-6

| Milestone | Observed outcome |
|---|---|
| 2. Lambda | Python 3.13 deployed, 256 MiB / 30 seconds; SQS batch size 1, zero batching window, ReportBatchItemFailures enabled |
| 3. Analytics | Glue and Athena deployed; all five query checks passed using the analyst role |
| 4. Access | Branch-role uploads succeeded; uploader, analyst, anonymous listing and existing-object read restrictions passed |
| 5. Monitoring | Four alarms deployed; subscription confirmed; operator confirmed receiving a failure alarm; final alarm states all OK |
| 6. Recovery | Isolated replay, crash recovery, five denied writes, actual DLQ arrival and redrive passed; primary configuration restored and temporary resources removed |

## Measured results

- Two ACCEPTED files and one REJECTED file produced 4 rows, 7 units, IDR 450,000.
- JKT / 2026-11-01: 250,000. BDG / 2026-11-02: 200,000.
- P001: 5 units / 175,000; P002: 1 unit / 150,000; P003: 1 unit / 125,000.
- Duplicate delivery left output keys and all SQL totals unchanged.
- Initial totals query `53ec13b1-dc72-4534-920a-7e4e901d7059` scanned 873 bytes,
  with 608 ms engine time and 724 ms total time. The date-filtered query scanned
  437 bytes and returned 2 rows / 3 units / 250,000. These tiny scans do not
  establish a meaningful billing reduction.
- Fifteen captured Lambda REPORT samples, including recovery invocations, showed
  maximum reported duration 2,014.49 ms and maximum memory use 93 MiB. Allocation
  stayed at 256 MiB / 30 seconds. This is not a production performance benchmark.

## Recovery evidence

An empty recovery bucket, ledger and separate Glue database were created. Replaying
the two accepted raw versions produced 4 rows / 7 units / 450,000 in the recovery
table. Recovery data was never registered in the primary table.

A simulated crash after output write left IN_PROGRESS. Retry after lease expiry
produced identical output bytes and one logical output object.

The denial test used the real ingestion queue with its unchanged 180-second
visibility timeout and receive-count threshold of five, while targeting isolated
output/ledger resources. CloudWatch recorded five AccessDenied failures. SQS moved
the message to the DLQ. Removing the denial and starting a real redrive completed
the source as ACCEPTED with 2 rows and 250,000 revenue. The captured DLQ receive
count includes an inspection receive; it is not an additional Lambda failure count.

Independent API checks confirmed the original Lambda environment and enabled
mapping, removed temporary policies, absent recovery bucket/table/database, empty
source and dead-letter queues, and four OK alarms. Primary queries again returned
4 rows / 7 units / 450,000. The final Terraform plan reported no resource changes.

## Local evidence

Review before sharing; these directories are ignored by Git:

- `evidence/live-baseline/`: source versions, ledger, query IDs/statistics/CSV exports.
- `evidence/after-duplicate/`: unchanged keys and repeated SQL checks.
- `evidence/20261104T153114Z/recovery/`: empty state, replay query, crash window,
  DLQ arrival/message attributes, redrive, restoration and cleanup.
- `evidence/final-verification/`: post-recovery SQL, thirteen access/precondition
  checks, empty queues, and independent cleanup assertions.
- `evidence/operations/`: 71 exported log events, metric data, alarm/action history,
  restored configuration and execution measurements.
- `evidence/email-delivery.json`: operator-confirmed subscription and failure email.
- `evidence/clean-source/`: 38 tests, packaging and Terraform init/validation passed
  in a clean source snapshot without local state or credentials. No fresh AWS
  provisioning was performed from this snapshot.
- `evidence/final-infrastructure-plan.json`: empty list of resource changes.
- `evidence/source-secret-check.json`: no key/private-key patterns in the current
  tracked/nonignored source scan. This is not a historical audit.
- `evidence/ci-deployment/`: captured logs from existing-state deployment and
  fresh provisioning in GitHub Actions.
- `evidence/first-environment-teardown/`: AWS API assertions and empty managed state
  before fresh provisioning.
- `evidence/fresh-deployment/`: fresh source versions, ledger and query results.
- `evidence/final-application-teardown/`: verified absence of all application services
  and an empty managed-resource list after destruction.
- `evidence/final-ci-cleanup/`: verification of removed CI state bucket, deployment
  role, project-created OIDC provider, and deployment configuration.

## Assignment verification matrix

| ID | Scenario | Status |
|---|---|---|
| 01 | Valid fixtures/totals | PASS, live AWS |
| 02 | Invalid file/report/no contribution | PASS, live AWS |
| 03 | Duplicate event | PASS, live AWS |
| 04 | Output-write crash and lease recovery | PASS, live AWS with injected failure |
| 05 | Denial, DLQ, restore, redrive | PASS, live AWS with isolated output/ledger |
| 06 | Uploader/analyst restrictions | PASS, actual assumed-role requests |
| 07 | Anonymous access | PASS, listings and object reads denied for all four buckets |
| 08 | Partition-filtered query | PASS, execution IDs/results/bytes recorded |
| 09 | Fresh-checkout deployment | PASS, clean GitHub runner provisioned 49 resources from verified empty state and passed upload/SQL checks |
| 10 | Isolated raw replay | PASS, recovery table totals matched |
| 11 | Alarm delivery and recovery | PASS, API history and operator-confirmed failure email; final alarms OK |
| 12 | Full application teardown | PASS, all 49 resources destroyed and absence independently verified; CI bootstrap also removed |

## Repository and deployment verification

The public GitHub repository was subsequently published. The Checks workflow
passed on 4 November 2026 for commit `35e2593` (run 41866925321), including tests,
packaging, Terraform formatting, initialization and validation. See ci-cd.md for
configuration steps.

The [29 December finalization Checks run](https://github.com/ayiinee/nusadata-aws-sales-pipeline/actions/runs/52539116637)
also passed for commit `6f21758`. The Deploy dev workflow was skipped because
the deployment gate remained disabled.

On 30 December, GitHub OIDC trust and a private versioned S3 state backend were
configured. The migrated state retained all existing application resources.
The initial deployment run exposed the immutable OIDC subject format used by
this repository. After correcting the exact trust subject, the
[deployment run](https://github.com/ayiinee/nusadata-aws-sales-pipeline/actions/runs/52709767738)
passed: Terraform updated five resources with zero additions or deletions,
all three fixture versions were reused, and Athena returned 4 rows, 7 units,
IDR 450,000. This verified a live authenticated CI deployment through remote state.

The initial environment was subsequently destroyed. AWS API checks confirmed
the four buckets, Lambda, event mapping, ledger, Glue database, Athena workgroup,
two SQS queues, SNS topic, IAM roles, alarms, and log group were absent. Terraform
contained no managed resources. The initial destroy exposed Athena's workgroup
history deletion requirement. The dedicated workgroup configuration and resumable
teardown were fixed; the [Checks run for the change](https://github.com/ayiinee/nusadata-aws-sales-pipeline/actions/runs/52711165017)
passed.

The [fresh deployment run](https://github.com/ayiinee/nusadata-aws-sales-pipeline/actions/runs/52711590390)
used commit `768731e`, a new GitHub-hosted runner, OIDC credentials, and the verified
empty remote application state. Terraform created 49 resources and changed or
destroyed none. All three source files were uploaded through their branch roles.
Athena returned 4 rows, 7 units, IDR 450,000, and 873/437 scan bytes. An independent
local query and ledger export reproduced those results from the new deployment.

The final Terraform destroy subsequently removed all 49 application resources.
Independent API checks verified the same service-level absences as the first
teardown and Terraform returned an empty managed-resource list. The project-created
GitHub OIDC provider was removed after checking that no other roles referenced it.
The deployment role, private state bucket and its object versions were also removed.
GitHub deployment secrets and the role/backend variables were deleted, and the
deployment gate was set to false. The repository and Actions run history remain
available. No active project application or CI bootstrap resources were retained.

On 29 December 2026 the existing AWS deployment was independently queried again:
4 rows, 7 units, IDR 450,000 and 873/437 bytes scanned. All four alarms were OK
and the SNS subscription was confirmed. Evidence is under `evidence/dec29-before-cleanup/`.

A four-minute English narrated portfolio walkthrough was rendered from the recorded
verification evidence in `build/nusadata-portfolio-demo.mp4` (local, ignored by Git).
It covers architecture, valid and rejected data, Athena, access checks and recovery.

The delayed account-wide billing export showed usage offset by credits and
included unrelated workloads. Project-only attribution was unavailable for the linked account. See
costs.md.
