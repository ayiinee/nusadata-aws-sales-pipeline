# Suggested 5-8 minute demonstration

A four-minute English narrated portfolio walkthrough was rendered locally on
29 December 2026 using the archived AWS verification results. Open
`build/nusadata-portfolio-demo.mp4`. The video uses evidence-derived diagrams and
tables, and identifies the original verification date. The following steps can
also be used for a live screen-recorded demonstration.

1. Explain the fictional consolidation problem and trace the README architecture.
2. Show Terraform definitions and the deployed Lambda/queue configuration. Explain
   that GUI inspection and infrastructure code describe the same AWS settings.
3. Run `python -m scripts.manage upload`. On an already-seeded environment this
   reuses existing versions. For a first-upload recording, use a deliberately fresh
   environment rather than inventing new fixture keys that duplicate business sales.
4. Run `python -m scripts.manage verify`; show totals, daily/branch/product results,
   query execution IDs and the measured partition scan comparison.
5. Show the rejected-file report and its line-2 negative-quantity reason.
6. Run `python -m scripts.manage duplicate`; show unchanged object count and totals.
7. Show the actual role and anonymous denial evidence from the security command.
8. Show recorded recovery evidence: empty recovery target, replay totals, crash
   lease and identical output, DLQ arrival, successful redrive, restored configuration,
   and received alarm email. Do not wait through all 15 minutes in a short recording.
9. Close with measured costs/credits, limitations, next improvement and teardown
   instructions. State which checks remain pending rather than claiming completion.
