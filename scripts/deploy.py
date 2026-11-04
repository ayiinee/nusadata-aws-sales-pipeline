"""Build, validate and deploy; a saved plan prevents changes between plan/apply."""
import argparse
import subprocess
import sys

from scripts.manage import ROOT, terraform


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Apply the reviewed saved plan.")
    args = parser.parse_args()
    subprocess.run([sys.executable, str(ROOT / "scripts" / "build.py")], check=True)
    terraform("init", "-input=false")
    terraform("fmt", "-check")
    terraform("validate")
    plan = str(ROOT / "build" / "deployment.tfplan")
    terraform("plan", "-input=false", "-out=" + plan)
    if args.apply:
        terraform("apply", "-input=false", plan)
    else:
        print("Plan saved. Apply with: terraform -chdir=infrastructure apply ../build/deployment.tfplan")


if __name__ == "__main__":
    main()
