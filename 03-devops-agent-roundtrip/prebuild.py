"""Stage the deployment package of the specialist for AgentCore direct code deployment.

    python prebuild.py          # stage into build/specialist-code
    python prebuild.py --clean  # restage from scratch

The runtime unzips the package into /var/task and runs the entry point. It does not
install anything, so every dependency goes in the package, built for Linux arm64 and
Python 3.12. app.py runs this at synth time. A CDK `bundling` option would need Docker.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import pathlib

HERE = pathlib.Path(__file__).parent.resolve()
SOURCE_DIR = HERE / "specialist"
STAGE_DIR = HERE / "build" / "specialist-code"

# Must match CodeConfiguration.Runtime in stacks/specialist.py.
PYTHON_VERSION = "3.12"

# AgentCore Runtime is arm64 only. Wheels are tagged with different manylinux
# generations, so the pip fallback passes all three.
PLATFORMS = [
    "manylinux2014_aarch64",
    "manylinux_2_17_aarch64",
    "manylinux_2_28_aarch64",
]

# Dropped from the staged tree. Bytecode compiled here may not load on the runtime.
PRUNE_DIRS = {"__pycache__", "tests", "test"}
PRUNE_SUFFIXES = {".pyc", ".pyo"}

ZIP_LIMIT_MB = 250


def run(args: list[str]) -> None:
    print(f"$ {' '.join(args)}")
    result = subprocess.run(args)
    if result.returncode != 0:
        raise SystemExit(f"prebuild failed: {' '.join(args)}")


def vendor_dependencies() -> None:
    """Cross-install arm64 wheels into the stage directory, with uv or else pip.

    --only-binary=:all: stops either tool from building a package for this machine.
    """
    requirements = SOURCE_DIR / "requirements.txt"
    uv = shutil.which("uv")
    if uv:
        run(
            [
                uv,
                "pip",
                "install",
                "--quiet",
                "--python-platform",
                "aarch64-manylinux2014",
                "--python-version",
                PYTHON_VERSION,
                "--target",
                str(STAGE_DIR),
                "--only-binary=:all:",
                "-r",
                str(requirements),
            ]
        )
        return

    args = [
        sys.executable,
        "-m",
        "pip",
        "install",
        "--quiet",
        "--disable-pip-version-check",
        "-r",
        str(requirements),
        "--target",
        str(STAGE_DIR),
        "--implementation",
        "cp",
        "--python-version",
        PYTHON_VERSION,
        "--only-binary=:all:",
        "--upgrade",
    ]
    for platform in PLATFORMS:
        args += ["--platform", platform]
    run(args)


def prune() -> None:
    removed = 0
    for root, dirnames, filenames in os.walk(STAGE_DIR, topdown=True):
        for name in list(dirnames):
            if name in PRUNE_DIRS:
                shutil.rmtree(pathlib.Path(root) / name, ignore_errors=True)
                dirnames.remove(name)
                removed += 1
        for name in filenames:
            if pathlib.Path(name).suffix in PRUNE_SUFFIXES:
                (pathlib.Path(root) / name).unlink(missing_ok=True)
                removed += 1
    print(f"pruned {removed} bytecode/test paths")


def fix_permissions() -> None:
    """Set 644 on files and 755 on directories, the modes the runtime can read."""
    for path in STAGE_DIR.rglob("*"):
        if path.is_dir():
            path.chmod(0o755)
        elif path.is_file():
            # Keep the exec bit that a wheel set.
            path.chmod(0o755 if path.stat().st_mode & 0o100 else 0o644)
    STAGE_DIR.chmod(0o755)


def copy_agent() -> None:
    """Copy agent.py to the root of the package, where the entry point ["agent.py"] finds it."""
    shutil.copy2(SOURCE_DIR / "agent.py", STAGE_DIR / "agent.py")
    (STAGE_DIR / "agent.py").chmod(0o644)
    print(f"staged agent.py -> {STAGE_DIR / 'agent.py'}")


def report_size() -> None:
    total = sum(p.stat().st_size for p in STAGE_DIR.rglob("*") if p.is_file())
    mb = total / 1024 / 1024
    print(f"staged {mb:.1f} MB unzipped in {STAGE_DIR}")
    if mb > 750:
        raise SystemExit(f"package is {mb:.0f} MB unzipped; the runtime limit is 750 MB")
    if mb > ZIP_LIMIT_MB * 3:
        print(f"warning: {mb:.0f} MB unzipped may exceed the {ZIP_LIMIT_MB} MB zipped limit")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--clean", action="store_true", help="remove the stage dir first")
    options = parser.parse_args()

    if options.clean and STAGE_DIR.exists():
        shutil.rmtree(STAGE_DIR)
    STAGE_DIR.mkdir(parents=True, exist_ok=True)

    vendor_dependencies()
    copy_agent()
    prune()
    fix_permissions()
    report_size()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
