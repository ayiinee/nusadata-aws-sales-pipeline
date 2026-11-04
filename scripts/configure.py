"""Create ignored local deployment settings from an existing AWS CLI profile."""
import argparse

from scripts.manage import ROOT, save, session


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ops-email", required=True)
    parser.add_argument("--profile", default="nusatix-dev")
    parser.add_argument("--region", default="ap-southeast-2")
    args = parser.parse_args()
    base = session(args.profile, args.region)
    identity = base.client("sts").get_caller_identity()
    arn = identity["Arn"]
    if ":assumed-role/" in arn:
        role_name = arn.split(":assumed-role/", 1)[1].split("/")[0]
        arn = base.client("iam").get_role(RoleName=role_name)["Role"]["Arn"]
    if arn.endswith(":root"):
        raise ValueError("Use your project identity, not a root session")
    save(ROOT / "infrastructure" / "local.auto.tfvars.json", {
        "aws_profile": args.profile, "trusted_operator_arn": arn, "ops_email": args.ops_email,
    })
    print("Saved ignored local settings; no credentials were written to the project.")


if __name__ == "__main__":
    main()
