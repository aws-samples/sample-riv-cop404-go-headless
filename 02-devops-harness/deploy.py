"""Deploy the DevOps harness to Amazon Bedrock AgentCore Runtime as a code zip.

    uv run deploy.py             # build, deploy, and print the next step
    npx aws-cdk deploy           # the same deploy, driven by the cdk command
    npx aws-cdk destroy          # remove the stack

`cdk.json` points the cdk command at this file. When the cdk command runs it, this file only
describes the stack. When you run it yourself, it also calls `npx aws-cdk deploy` for you.

deploy.py reads devops.env, and a variable set in your shell wins over the file. It turns an
Agent Space name into its id here, on your laptop, so the runtime role never lists Agent
Spaces. The role can call two Bedrock models, write its logs, and use the DevOps Agent MCP
tools on that one Agent Space. Callers authenticate with SigV4, the runtime default.
"""

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import aws_cdk as cdk
from aws_cdk import aws_bedrockagentcore as agentcore
from aws_cdk import aws_iam as iam

HERE = Path(__file__).parent
BUILD = HERE / ".build"
STACK = "DevOpsHarness"
ENV_FILE = HERE / "devops.env"
FILES = ["agent.py", "logs_mcp.py"]  # the runtime code, next to its dependencies
# Must match ORCHESTRATOR_MODEL and REVIEWER_MODEL in agent.py.
PROFILES = ["us.anthropic.claude-sonnet-5", "us.anthropic.claude-opus-5-5"]


def log(message: str) -> None:
    """Report progress on stderr, which the cdk command passes through to the terminal."""
    print(f"[deploy.py] {message}", file=sys.stderr, flush=True)


def load_env_file(path: Path = ENV_FILE) -> None:
    """Load KEY=VALUE lines from devops.env. A variable already set in the shell wins."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def resolve_space_id(value: str, region: str) -> str:
    """Return the Agent Space id for an id or a name, with devops-agent ListAgentSpaces."""
    import boto3  # here, not at the top: only a deploy needs it

    spaces = boto3.client("devops-agent", region_name=region).list_agent_spaces()["agentSpaces"]
    for space in spaces:
        if value in (space["agentSpaceId"], space.get("name")):
            return space["agentSpaceId"]
    names = ", ".join(sorted(s.get("name", "") for s in spaces))
    raise SystemExit(f"no Agent Space {value!r} in {region}. These exist: {names}")


def devops_environment() -> dict:
    """Return the DevOps Agent settings for the runtime, with the Agent Space name resolved."""
    space = os.environ.get("AGENT_SPACE_ID")
    if not space:
        log("no AGENT_SPACE_ID, so the orchestrator gets no devops_ tools")
        return {}
    region = os.environ.get("DEVOPS_AGENT_REGION", "us-east-1")
    settings = {"AGENT_SPACE_ID": resolve_space_id(space.strip(), region),
                "DEVOPS_AGENT_REGION": region}
    log(f"Agent Space {space!r} is {settings['AGENT_SPACE_ID']} in {region}")
    return settings


def stage() -> Path:
    """Build the zip contents: the runtime files plus their dependencies for linux/arm64.

    The AgentCore Python runtimes run on Amazon Linux 2023 (glibc 2.34), so uv installs
    manylinux wheels up to 2_34, and --only-binary stops it compiling for this machine.
    """
    started = time.monotonic()
    log("staging dependencies for linux/arm64 on Python 3.12")
    shutil.rmtree(BUILD, ignore_errors=True)
    BUILD.mkdir()
    requirements = BUILD / "requirements.txt"
    subprocess.run(
        ["uv", "export", "--frozen", "--no-dev", "--no-emit-project", "--no-hashes",
         "--quiet", "--output-file", str(requirements)],
        cwd=HERE,
        check=True,
    )
    subprocess.run(
        ["uv", "pip", "install", "--quiet", "--target", str(BUILD),
         "--python-platform", "aarch64-manylinux_2_34", "--python-version", "3.12",
         "--only-binary", ":all:", "--requirement", str(requirements)],
        cwd=HERE,
        check=True,
    )
    for name in FILES:
        shutil.copy(HERE / name, BUILD)
    files = [p for p in BUILD.rglob("*") if p.is_file()]
    size = sum(p.stat().st_size for p in files) / 1e6
    log(f"staged {len(files)} files, {size:.0f} MB, in {time.monotonic() - started:.0f}s")
    return BUILD


def build_app() -> cdk.App:
    """Describe the stack. The cdk command calls this file to get exactly this."""
    load_env_file()
    devops_env = devops_environment()
    app = cdk.App()
    stack = cdk.Stack(app, STACK)

    runtime = agentcore.Runtime(
        stack,
        "Harness",
        runtime_name="devops_harness",
        agent_runtime_artifact=agentcore.AgentRuntimeArtifact.from_code_asset(
            path=str(stage()),
            runtime=agentcore.AgentCoreRuntime.PYTHON_3_12,
            entrypoint=["agent.py"],
        ),
        environment_variables={
            "BYPASS_TOOL_CONSENT": "true",  # headless, so no prompt can be answered
            **devops_env,
        },
    )

    # The two models. Each profile, plus its foundation model in every Region the profile
    # routes to: a cross-Region profile calls the model in another Region.
    resources = []
    for profile in PROFILES:
        model = profile.split(".", 1)[1]
        resources += [
            f"arn:aws:bedrock:{stack.region}:{stack.account}:inference-profile/{profile}",
            f"arn:aws:bedrock:*::foundation-model/{model}",
            f"arn:aws:bedrock:::foundation-model/{model}",
        ]
    runtime.add_to_role_policy(iam.PolicyStatement(
        sid="TheTwoModels",
        actions=["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"],
        resources=resources,
    ))

    # The actions behind the four DevOps Agent MCP tools in agent.py: devops_investigate creates
    # a backlog task, devops_get_task reads it, and the other two read its executions and
    # findings. Only on that one space.
    if devops_env.get("AGENT_SPACE_ID"):
        runtime.add_to_role_policy(iam.PolicyStatement(
            sid="DevOpsAgentMcp",
            actions=["aidevops:CreateBacklogTask", "aidevops:GetBacklogTask",
                     "aidevops:ListExecutions", "aidevops:ListJournalRecords"],
            resources=[f"arn:aws:aidevops:{devops_env['DEVOPS_AGENT_REGION']}:{stack.account}:"
                       f"agentspace/{devops_env['AGENT_SPACE_ID']}"],
        ))

    cdk.CfnOutput(stack, "RuntimeArn", value=runtime.agent_runtime_arn)
    return app


def deploy() -> None:
    """Run the cdk deploy, then name the next command."""
    subprocess.run(
        ["npx", "--yes", "aws-cdk", "deploy", "--require-approval", "never"],
        cwd=HERE,
        check=True,
    )
    print("\nDeployed. Now run:  uv run cli.py")


# The cdk command sets CDK_OUTDIR when it reads this file, and then it wants the stack and
# nothing else. Without that variable a person ran the file, so deploy for them. An import
# does neither.
if os.environ.get("CDK_OUTDIR"):
    build_app().synth()
elif __name__ == "__main__":
    deploy()
