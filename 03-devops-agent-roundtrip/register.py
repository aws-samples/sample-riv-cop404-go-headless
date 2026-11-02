"""Register the specialist as a remote agent of the Agent Space, so DevOps Agent can call it.

    uv run register.py

Two calls. register_service creates a `remoteagentsigv4` service: the agent card URL, a
name without spaces, and an authorizationConfig with the Region, the signing service and
the role DevOps Agent assumes. associate_service then attaches it to the Agent Space with
an empty configuration.

Run it once. A second run registers a second service. Run it again only when the runtime
ARN, the invoke role or the signing service changes.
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
SPECIALIST_NAME = os.environ.get("SPECIALIST_NAME", "deployment_topology_agent")


def require(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        print(f"{name} is not set -- run `uv run deploy.py` first", file=sys.stderr)
        raise SystemExit(1)
    return value


def agent_card_url(runtime_arn: str) -> str:
    """Return the agent card URL, read back from the runtime with GetAgentCard.

    A URL built by hand can differ from the one the runtime serves, and then the call
    fails with 404 UnknownOperationException.
    """
    agentcore = boto3.client("bedrock-agentcore", region_name=REGION)
    card = agentcore.get_agent_card(
        agentRuntimeArn=runtime_arn,
        runtimeSessionId=str(uuid.uuid4()),
    )
    body = card.get("agentCard", card)
    if isinstance(body, (bytes, bytearray)):
        body = json.loads(body)
    url = body.get("url")
    if not url:
        print("agent card has no url field; cannot register", file=sys.stderr)
        raise SystemExit(1)
    # The card advertises the invocations URL. Registration wants the card path under it.
    if not url.endswith("/.well-known/agent-card.json"):
        url = url.rstrip("/") + "/.well-known/agent-card.json"
    return url


def register_remote_agent(devops, agent_space_id: str, runtime_arn: str, invoke_role_arn: str):
    """Register the specialist as a remote agent and associate it with the Agent Space."""
    endpoint = agent_card_url(runtime_arn)
    print(f"agent card endpoint: {endpoint}")

    try:
        service = devops.register_service(
            service="remoteagentsigv4",
            serviceDetails={
                "remoteagentsigv4": {
                    # The service rejects names that contain spaces.
                    "name": SPECIALIST_NAME,
                    "endpoint": endpoint,
                    "description": (
                        "Internal deployment topology, ownership and recent-change "
                        "specialist. Use when an investigation needs to know how a "
                        "service is deployed or who owns it."
                    ),
                    "authorizationConfig": {
                        "region": REGION,
                        # The signing service is the callee's: the specialist runs on
                        # AgentCore, so DevOps Agent signs as bedrock-agentcore.
                        "service": "bedrock-agentcore",
                        "roleArn": invoke_role_arn,
                    },
                }
            },
        )
    except ClientError as exc:
        _explain_registration_failure(exc, agent_space_id, runtime_arn)
        raise

    service_id = service["serviceId"]
    print(f"registered remote agent serviceId={service_id}")

    devops.associate_service(
        agentSpaceId=agent_space_id,
        serviceId=service_id,
        # Empty for this service type. The name belongs to register_service.
        configuration={"remoteagentsigv4": {}},
    )
    print(f"associated {service_id} with agent space {agent_space_id}")
    return service_id


def _explain_registration_failure(exc: ClientError, agent_space_id: str, runtime_arn: str) -> None:
    """Print what the service said, and what still works without the registration."""
    message = exc.response.get("Error", {}).get("Message", "")
    print(
        "\n"
        f"Registration was rejected: {message}\n"
        "\n"
        "  Check that the invoke role trusts aidevops.amazonaws.com on service/*, and\n"
        "  that you call it with permission to register and associate services.\n"
        "  Everything else in this chapter still works: the runtime is deployed, the\n"
        "  agent card is served, and orchestrator.py and cli.py do not need registration.\n"
        "\n"
        f"    region            {REGION}\n"
        f"    agent space       {agent_space_id}\n"
        f"    runtime ARN       {runtime_arn}\n",
        file=sys.stderr,
    )


def main() -> int:
    agent_space_id = require("AGENT_SPACE_ID")
    runtime_arn = require("SPECIALIST_RUNTIME_ARN")
    invoke_role_arn = require("SPECIALIST_INVOKE_ROLE_ARN")

    devops = boto3.client("devops-agent", region_name=REGION)

    print("--- A2A in: registering our specialist as a remote agent ---")
    register_remote_agent(devops, agent_space_id, runtime_arn, invoke_role_arn)

    print("\nNext: uv run orchestrator.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
