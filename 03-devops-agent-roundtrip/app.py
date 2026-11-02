#!/usr/bin/env python
"""The CDK app of the chapter: the Agent Space stack and the specialist stack.

    npx aws-cdk deploy --all                                    # both stacks
    npx aws-cdk deploy --all -c local-build=true                # container build, needs Docker
    npx aws-cdk deploy COP404-DemoWorkload -c demo-workload=true   # the broken checkout workload

`cdk.json` points the cdk command at this file. By default the specialist ships as an
AgentCore direct code deployment, so prebuild.py stages the arm64 package here, at
synth time, and no Docker daemon is needed.

The demo workload is in the app only when its context flag is set, and then the two
round-trip stacks are not, so `--all` never reaches both at once. stacks/demo_workload.py
explains its deploy sequence.
"""

import os
import pathlib
import subprocess
import sys

import aws_cdk as cdk

import region as region_mod
from stacks.agent_space import AgentSpaceStack
from stacks.demo_workload import DemoWorkloadStack
from stacks.specialist import SpecialistStack

HERE = pathlib.Path(__file__).parent.resolve()
TRUE = {"1", "true", "yes"}

app = cdk.App()

region = region_mod.resolve()
region_mod.warn_if_not_chapter_region(region)

env = cdk.Environment(account=os.environ.get("CDK_DEFAULT_ACCOUNT"), region=region)
print(f"targeting region {region}", file=sys.stderr)


def flag(context_key: str, env_var: str) -> bool:
    """Read a switch from CDK context or, so it survives deploy.py, from the environment."""
    value = app.node.try_get_context(context_key) or os.environ.get(env_var, "")
    return str(value).lower() in TRUE


if flag("demo-workload", "COP404_DEMO_WORKLOAD"):
    DemoWorkloadStack(
        app,
        "COP404-DemoWorkload",
        env=env,
        # -c pool-size=50 is the state before the change; -c health-path=/ is healthy.
        pool_size=str(app.node.try_get_context("pool-size") or "5"),
        health_path=str(app.node.try_get_context("health-path") or "/health"),
    )
    app.synth()
    sys.exit(0)

local_build = bool(app.node.try_get_context("local-build")) or os.environ.get(
    "COP404_LOCAL_BUILD", ""
).lower() in TRUE

if not local_build:
    # stdout carries the synthesized template, so the prebuild output goes to stderr.
    print("staging specialist deployment package (no Docker)...", file=sys.stderr)
    subprocess.run(
        [sys.executable, str(HERE / "prebuild.py")],
        cwd=HERE,
        check=True,
        stdout=sys.stderr,
    )

agent_space = AgentSpaceStack(app, "COP404-AgentSpace", env=env)

specialist = SpecialistStack(
    app,
    "COP404-Specialist",
    env=env,
    agent_space_id=agent_space.agent_space_id,
    local_build=local_build,
)
specialist.add_stack_dependency(agent_space)

app.synth()
