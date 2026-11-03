"""Check what deploy.py and register.py created, and print one line per check.

    uv run test.py

Needs roundtrip.env. It checks four claims: the Agent Space exists, the specialist
runtime is READY, the runtime serves its agent card, and a remote agent is registered.
GetAgentCard reads metadata and does not start the runtime.
"""

from __future__ import annotations

import json
import os
import sys
import uuid

import boto3
from botocore.exceptions import ClientError

from region import CHAPTER_REGION

REGION = os.environ.get("AWS_REGION", CHAPTER_REGION)

PASS = "  ok   "
FAIL = "  FAIL "


def check_agent_space(agent_space_id: str) -> bool:
    """Check that the Agent Space exists."""
    devops = boto3.client("devops-agent", region_name=REGION)
    try:
        space = devops.get_agent_space(agentSpaceId=agent_space_id)
    except ClientError as exc:
        print(f"{FAIL} agent space {agent_space_id}: {exc.response['Error']['Code']}")
        return False
    # GetAgentSpace returns the body under `agentSpace`.
    body = space.get("agentSpace") or space
    print(f"{PASS} agent space {body.get('name', agent_space_id)} ({agent_space_id})")
    return True


def check_runtime(runtime_arn: str) -> bool:
    """Check that the runtime is READY, and print its protocol and packaging."""
    control = boto3.client("bedrock-agentcore-control", region_name=REGION)
    try:
        # The control plane takes agentRuntimeId. The data plane, get_agent_card below,
        # takes agentRuntimeArn.
        runtime = control.get_agent_runtime(agentRuntimeId=runtime_arn.split("/")[-1])
    except ClientError as exc:
        print(f"{FAIL} runtime: {exc.response['Error']['Code']}")
        return False
    status = runtime.get("status", "UNKNOWN")
    protocol = (runtime.get("protocolConfiguration") or {}).get("serverProtocol", "")
    artifact = runtime.get("agentRuntimeArtifact") or {}
    packaging = "code" if "codeConfiguration" in artifact else "container"
    ok = status in {"READY", "ACTIVE"}
    print(
        f"{PASS if ok else FAIL} runtime status={status} protocol={protocol or 'A2A'} "
        f"packaging={packaging}"
    )
    return ok


def check_agent_card(runtime_arn: str) -> bool:
    """Check that the runtime serves an agent card, and print its skills."""
    agentcore = boto3.client("bedrock-agentcore", region_name=REGION)
    try:
        card = agentcore.get_agent_card(
            agentRuntimeArn=runtime_arn, runtimeSessionId=str(uuid.uuid4())
        )
    except ClientError as exc:
        code = exc.response["Error"]["Code"]
        print(f"{FAIL} agent card: {code}")
        if "ValidationException" in code:
            print("         ProtocolConfiguration must be A2A for GetAgentCard to work")
        return False
    body = card.get("agentCard", card)
    if isinstance(body, (bytes, bytearray)):
        body = json.loads(body)
    skills = [s.get("id") or s.get("name") for s in body.get("skills") or []]
    print(f"{PASS} agent card name={body.get('name')!r} {len(skills)} skills={skills}")
    return True


def check_registration(agent_space_id: str) -> bool:
    """Check that a remoteagentsigv4 service is registered."""
    devops = boto3.client("devops-agent", region_name=REGION)
    try:
        services = devops.list_services(filterServiceType="remoteagentsigv4")
    except ClientError as exc:
        print(f"{FAIL} list_services: {exc.response['Error']['Code']}")
        return False
    found = services.get("services") or []
    if not found:
        print(f"{FAIL} no remoteagentsigv4 service registered -- run `uv run register.py`")
        return False
    print(f"{PASS} {len(found)} remote agent(s) registered")
    for service in found:
        print(f"         serviceId={service.get('serviceId')} name={service.get('name')}")
    return True


def main() -> int:
    agent_space_id = os.environ.get("AGENT_SPACE_ID")
    runtime_arn = os.environ.get("SPECIALIST_RUNTIME_ARN")
    if not agent_space_id or not runtime_arn:
        print("source roundtrip.env first (or run `uv run deploy.py`)", file=sys.stderr)
        return 1

    print(f"region {REGION}\n")
    results = [
        check_agent_space(agent_space_id),
        check_runtime(runtime_arn),
        check_agent_card(runtime_arn),
        check_registration(agent_space_id),
    ]
    failed = results.count(False)
    print(f"\n{len(results) - failed}/{len(results)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
