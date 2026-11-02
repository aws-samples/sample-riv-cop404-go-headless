"""Deploy the Agent Space stack and the specialist stack, then write roundtrip.env.

    uv run deploy.py                  # direct code deployment, no Docker
    uv run deploy.py --local-build    # container build from specialist/Dockerfile, needs Docker
    uv run deploy.py --chat-as <role ARN>   # that role's chats show in its web app list

roundtrip.env holds the ids and ARNs that register.py, test.py and cli.py read. It is
not committed.
"""

from __future__ import annotations

import json
import os
import pathlib
import shutil
import subprocess
import sys

import region as region_mod

HERE = pathlib.Path(__file__).parent
ENV_FILE = HERE / "roundtrip.env"
OUTPUTS_FILE = HERE / "cdk-outputs.json"

STACKS = ["COP404-AgentSpace", "COP404-Specialist"]

# Stack output key -> environment variable the other scripts read.
WANTED = {
    "AgentSpaceId": "AGENT_SPACE_ID",
    "SpecialistRuntimeArn": "SPECIALIST_RUNTIME_ARN",
    "SpecialistInvokeRoleArn": "SPECIALIST_INVOKE_ROLE_ARN",
}


def run(*args: str) -> None:
    print(f"$ {' '.join(args)}")
    result = subprocess.run(args, cwd=HERE)
    if result.returncode != 0:
        raise SystemExit(result.returncode)


def main() -> int:
    # The same resolution app.py uses, so the two cannot disagree.
    region = region_mod.resolve()
    region_mod.warn_if_not_chapter_region(region)
    local_build = "--local-build" in sys.argv

    print(f"deploying to {region}")
    if local_build:
        print("packaging: container build from specialist/Dockerfile (needs Docker)\n")
        if shutil.which("docker") is None:
            print("--local-build needs docker on PATH", file=sys.stderr)
            return 1
    else:
        print("packaging: AgentCore direct code deployment (no Docker)\n")

    # npx aws-cdk matches the CLI to aws-cdk-lib in pyproject.toml. An older global cdk
    # fails with "Cloud assembly schema version mismatch". Node version: .node-version.
    cdk_cmd = (os.environ.get("CDK_BIN") or "npx aws-cdk").split()

    args = [
        *cdk_cmd,
        "deploy",
        "--all",
        "--require-approval",
        "never",
        "--outputs-file",
        str(OUTPUTS_FILE),
    ]
    if local_build:
        args += ["-c", "local-build=true"]
    if "--chat-as" in sys.argv:
        # this role may sign chats as the operator role, so they show in your web app
        args += ["-c", f"chat-as={sys.argv[sys.argv.index('--chat-as') + 1]}"]
    run(*args)

    if not OUTPUTS_FILE.exists():
        print("no outputs file written; cannot continue", file=sys.stderr)
        return 1

    outputs = json.loads(OUTPUTS_FILE.read_text())
    flat: dict[str, str] = {}
    for stack in STACKS:
        flat.update(outputs.get(stack, {}))

    lines = [f"export AWS_REGION={region}"]
    missing = []
    for key, var in WANTED.items():
        value = flat.get(key)
        if value:
            lines.append(f"export {var}={value}")
        else:
            missing.append(key)

    if "--chat-as" in sys.argv and flat.get("OperatorAppRoleArn"):
        # orchestrator chats are then signed as you in the web app, so they show in your list
        lines.append(f"export OPERATOR_ROLE_ARN={flat['OperatorAppRoleArn']}")
    ENV_FILE.write_text("\n".join(lines) + "\n")
    print(f"\nwrote {ENV_FILE.name}:")
    for line in lines:
        print(f"  {line}")

    if missing:
        print(f"\nmissing outputs: {', '.join(missing)}", file=sys.stderr)
        return 1

    print(
        "\nNext:\n"
        "  source roundtrip.env\n"
        "  uv run register.py     # make the specialist callable by DevOps Agent\n"
        "  uv run cli.py          # run the round trip\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
