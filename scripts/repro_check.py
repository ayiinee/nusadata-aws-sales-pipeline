"""Verify a clean source snapshot without local state or project credentials.

This checks tests/build/schema validation, not a fresh AWS provisioning run.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from scripts.manage import ROOT, save


def main():
    build = (ROOT / "build").resolve()
    build.mkdir(exist_ok=True)
    evidence = ROOT / "evidence" / "clean-source"
    evidence.mkdir(parents=True, exist_ok=True)
    files = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=ROOT, capture_output=True, check=True).stdout.decode().split("\0")
    terraform_binary = os.environ.get("TERRAFORM_BIN") or shutil.which("terraform")
    if not terraform_binary:
        raise RuntimeError("Terraform must be on PATH")
    with tempfile.TemporaryDirectory(prefix="clean-source-", dir=build) as directory:
        stage = Path(directory).resolve()
        if not stage.is_relative_to(build):
            raise ValueError("Unexpected staging location")
        for relative in files:
            if not relative:
                continue
            parts = Path(relative).parts
            if any(part in (".terraform", ".local", ".aws", "build", "evidence") for part in parts) or ".tfstate" in relative or relative.endswith((".tfplan", ".tfvars", ".tfvars.json")):
                raise ValueError("Sensitive/local file must not be tracked or included: " + relative)
            source = ROOT / relative
            target = (stage / relative).resolve()
            if not target.is_relative_to(stage):
                raise ValueError("Unexpected source path")
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
        env = dict(os.environ)
        env.pop("PYTHONPATH", None)
        scratch = stage / "build" / "tmp"
        scratch.mkdir(parents=True)
        env.update(TEMP=str(scratch), TMP=str(scratch), TMPDIR=str(scratch))
        commands = [
            [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
            [sys.executable, "scripts/build.py"],
            [terraform_binary, "-chdir=infrastructure", "init", "-backend=false", "-input=false", "-plugin-dir=" + str(ROOT / "infrastructure" / ".terraform" / "providers")],
            [terraform_binary, "-chdir=infrastructure", "validate", "-no-color"],
        ]
        for index, command in enumerate(commands):
            result = subprocess.run(command, cwd=stage, env=env, capture_output=True, text=True)
            (evidence / f"step-{index + 1}.txt").write_text(result.stdout + result.stderr, encoding="utf-8")
            if result.returncode:
                raise RuntimeError(f"Clean-source step {index + 1} failed; inspect evidence")
            print(f"Clean-source step {index + 1}/{len(commands)} passed", flush=True)
        save(evidence / "result.json", {"source_files": len([x for x in files if x]), "tests_build_and_validation_passed": True,
             "fresh_aws_provisioning_performed": False, "local_tfstate_or_credentials_copied": False})


if __name__ == "__main__":
    main()
