# CI/CD setup

Pull-request checks run tests, deterministic packaging, Terraform formatting and
validation without AWS credentials. A local backend is used during development.

The deployment workflow is deliberately disabled until repository variables
AWS_DEPLOY_ROLE_ARN and TF_STATE_BUCKET exist. A fresh runner must never deploy
this configuration with an empty local state: that would lose management of the
existing environment. No GitHub repository/remote has been supplied yet.

Before enabling deploy:

1. Choose the intended repository and deployment branch (workflow currently uses
   master) and configure a protected GitHub environment named dev.
2. Create or reuse a private, encrypted, versioned S3 state bucket with TLS required
   and tightly scoped state/lock-object access. Keep it outside the application
   teardown boundary. Do not create an AWS Organization or change account plan as
   part of CI setup.
3. Add an S3 backend block locally; run Terraform init with migration to key
   nusadata/dev/terraform.tfstate. Back up local state first and verify a no-change
   plan after migration. Never put state in Git.
4. Configure GitHub OIDC trust with audience sts.amazonaws.com and exact subject
   repo:OWNER/REPOSITORY:environment:dev. Restrict environment deployment branches
   to master. Do not use wildcard repository trust or long-term access keys.
5. Scope the deployment role to nusadata-dev resource ARNs, the nusadata_dev Glue
   catalog objects, the state bucket, the processor role for iam:PassRole, and role
   assumptions needed for uploader/analyst smoke checks. List/describe actions
   without resource-level support may require Resource '*'; document those cases.
   Deployment access to manage project IAM policies remains privileged and must
   only be available to the intended repository/environment.
6. Set AWS_DEPLOY_ROLE_ARN, AWS_OPERATOR_ROLE_ARN, TF_STATE_BUCKET and OPS_EMAIL
   repository/environment variables. The workflow supplies only its exact deployment
   role ARN through additional_operator_arns for role-based smoke checks; local
   defaults continue to trust only the explicitly configured operator role.
7. Run the PR workflow, review a saved deployment plan, merge to master, and retain
   the run URL and smoke-query evidence. Uploads reuse existing fixture versions.

The generated backend block exists only on the CI runner. Keep the corresponding
local backend block and ignored backend settings after state migration. A remote
state bucket and deployment trust are not claimed as deployed in this session.

Reference: [GitHub OIDC in AWS](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_create_for-idp_oidc.html).
