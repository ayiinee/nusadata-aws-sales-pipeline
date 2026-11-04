"""Build a deterministic Lambda zip with pinned, Linux-compatible dependencies."""
import subprocess
import os
import sys
import tempfile
import zipfile
import shutil
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    output = ROOT / "build" / "processor.zip"
    output.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="nusadata-build-", dir=output.parent) as staging:
        dependencies = Path(staging) / "dependencies"
        dependencies.mkdir()
        scratch = Path(staging) / "tmp"
        scratch.mkdir()
        build_env = dict(os.environ, TEMP=str(scratch), TMP=str(scratch), TMPDIR=str(scratch))
        missing = []
        for requirement in (ROOT / "requirements-lambda.txt").read_text().splitlines():
            name, version = requirement.split("==")
            try:
                distribution = metadata.distribution(name)
            except metadata.PackageNotFoundError:
                distribution = None
            if distribution is None or distribution.version != version:
                missing.append(requirement)
                continue
            for relative in distribution.files:
                if ".." in relative.parts or "__pycache__" in relative.parts or relative.suffix == ".pyc":
                    continue
                if relative.suffix in (".pyd", ".so", ".dll"):
                    raise RuntimeError("Installed native dependencies must be built for Lambda separately")
                target = dependencies / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(distribution.locate_file(relative), target)
        if missing:
            subprocess.run([
            sys.executable, "-m", "pip", "install", "--disable-pip-version-check",
            "--no-cache-dir", "--no-deps",
            "--only-binary=:all:", "--platform", "manylinux2014_x86_64",
            "--implementation", "cp", "--python-version", "3.13", "--abi", "cp313",
            "--target", str(dependencies), *missing,
            ], check=True, env=build_env)
        entries = {}
        for folder, prefix in [(dependencies, ""), (ROOT / "src", "src/")]:
            for file in folder.rglob("*"):
                if file.is_file() and "__pycache__" not in file.parts and file.suffix != ".pyc":
                    entries[prefix + file.relative_to(folder).as_posix()] = file
        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
            for name, file in sorted(entries.items()):
                info = zipfile.ZipInfo(name, date_time=(2020, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o100644 << 16
                archive.writestr(info, file.read_bytes())
    print(f"Built {output.name}: {output.stat().st_size} bytes")


if __name__ == "__main__":
    main()
