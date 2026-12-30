# CI/CD setup

Pull-request checks run tests, deterministic packaging, Terraform formatting and
validation without AWS credentials. A local backend is used during development.

The deployment workflow is disabled until the repository variables
DEPLOY_ENABLED, AWS_DEPLOY_ROLE_ARN and TF_STATE_BUCKET are configured. A fresh runner must never deploy
this configuration with an empty local state while the existing environment is
deployed: that would lose management of the existing environment. The repository
is [ayiinee/nusadata-aws-sales-pipeline](https://github.com/ayiinee/nusadata-aws-sales-pipeline),
with `main` as its default branch.

The [Checks workflow run](https://github.com/ayiinee/nusadata-aws-sales-pipeline/actions/runs/41866925321)
passed on 4 November 2026 for commit `35e2593`, including the tests, Lambda package,
Terraform formatting, initialization, and validation.

On 30 December 2026, the deployment workflow was exercised against both the
existing migrated state and a verified empty application state. The [existing-state
run](https://github.com/ayiinee/nusadata-aws-sales-pipeline/actions/runs/52709767738)
reused all source versions. The [fresh provisioning
run](https://github.com/ayiinee/nusadata-aws-sales-pipeline/actions/runs/52711590390)
created all 49 Terraform resources and passed the upload and Athena smoke checks.

Following successful verification, both the application and the temporary CI
bootstrap were removed. The deployment gate is false; the state bucket, its
versions, deployment role, project-created OIDC provider and deployment
credentials/configuration were removed. The workflow remains in the repository
and can be configured again using the setup below.

Before enabling deploy:

1. Configure a protected GitHub environment named dev for the existing repository
   and `main` deployment branch.
2. Create or reuse a private, encrypted, versioned S3 state bucket with TLS required
   and tightly scoped state/lock-object access. Keep it outside the application
   teardown boundary. Do not create an AWS Organization or change account plan as
   part of CI setup.
3. Add an S3 backend block locally; run Terraform init with migration to key
   nusadata/dev/terraform.tfstate. Back up local state first and verify a no-change
   plan after migration. Never put state in Git.
4. Configure GitHub OIDC trust with audience sts.amazonaws.com and exact subject.
   Check the repository's `actions/oidc/customization/sub` API. Where immutable
   subjects are enabled, use the returned `sub_claim_prefix` followed by
   `:environment:dev`; otherwise use `repo:OWNER/REPOSITORY:environment:dev`.
   Restrict environment deployment branches
   to `main`. Do not use wildcard repository trust or long-term access keys.
5. Scope the deployment role to nusadata-dev resource ARNs, the nusadata_dev Glue
   catalog objects, the state bucket, the processor role for iam:PassRole, and role
   assumptions needed for uploader/analyst smoke checks. List/describe actions
   without resource-level support may require Resource '*'; document those cases.
   Deployment access to manage project IAM policies remains privileged and must
   only be available to the intended repository/environment.
6. Set AWS_DEPLOY_ROLE_ARN, AWS_OPERATOR_ROLE_ARN and TF_STATE_BUCKET as repository
   variables, and OPS_EMAIL as an environment secret. Set DEPLOY_ENABLED to true only
   after the backend and trust are configured. Turn it off before final teardown.
   The workflow supplies only its exact deployment
   role ARN through additional_operator_arns for role-based smoke checks; local
   defaults continue to trust only the explicitly configured operator role.
7. Run the PR workflow, review a saved deployment plan, merge to `main`, and retain
   the run URL and smoke-query evidence. Uploads reuse existing fixture versions.

The generated backend block exists on the CI runner. While remote state is live,
keep the corresponding local backend block and ignored backend settings. After
verified teardown, disable deployment, archive the empty state, remove the
project-specific bootstrap, and reinitialize the local Terraform backend.

Reference: [GitHub OIDC in AWS](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_create_for-idp_oidc.html).
