"""A Strands agent that AWS DevOps Agent calls over A2A, for knowledge AWS APIs do not have.

    cd specialist && uv run --with-requirements requirements.txt agent.py    # A2A on :9000

DevOps Agent can read your AWS account. It cannot read your service registry or your
change calendar. This agent answers from those: who owns a service, the promotion order
of its stages, whether a change freeze applies, which planned operations or security
holds are in effect, the rollback rule, and the blast radius. It does not report what
changed or what the metrics show, because the caller reads those from AWS itself.

    AWS APIs know          |  only the owning org knows
    -----------------------+---------------------------------------------
    what changed, when     |  who owns it, who is on call
    which revision         |  the promotion order between stages
    CPU, p99, error rate   |  whether this stage is under a change freeze
    the task definition    |  that rolling back by hand violates the runbook
    the VPC topology       |  that a dependency is a third party, not an AWS service
    the alarm fired        |  whether this service is customer-facing

serve_a2a provides /ping, serves our agent card and sets the runtime URL on it.
A2A servers on AgentCore Runtime listen on port 9000.
"""

import json
import logging
import os
from datetime import date

from a2a.types import AgentCapabilities, AgentCard, AgentSkill
from bedrock_agentcore.runtime import serve_a2a
from strands import Agent, tool
from strands.multiagent.a2a.executor import StrandsA2AExecutor

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
logger = logging.getLogger(__name__)

# A stand-in for a service registry, hard-coded so every run gives the same answer. To
# use a real source, keep the tool signatures and replace the dictionaries. Nothing here
# carries a timestamp: when something changed is for the caller to read from AWS.
SERVICE_REGISTRY = {
    "checkout-service": {
        "owner": "team-checkout",
        "on_call": "@checkout-oncall",
        "escalation": "team-checkout-managers",
        "tier": "TIER-1, customer-facing — revenue path",
        "stages": ["beta", "gamma", "prod-us-west-2", "prod-us-east-1"],
        "deploys_to": "ECS Fargate behind an ALB",
        "depends_on": [
            {"service": "cart-service", "kind": "internal"},
            {"service": "inventory-service", "kind": "internal"},
            # Outside the account, so AWS cannot see it.
            {"service": "northstar-payments", "kind": "third-party, outside our account"},
        ],
        "consumed_by": ["storefront-web", "mobile-bff", "order-history-service"],
        "rollback": (
            "Roll back through the pipeline only. Hand-editing the ECS task definition "
            "bypasses the canary and desynchronises the pipeline's view of prod."
        ),
        "known_good": {"prod-us-east-1": None},  # the pipeline's record: none has passed prod-us-east-1
    },
    "cart-service": {
        "owner": "team-cart",
        "on_call": "@cart-oncall",
        "escalation": "team-cart-managers",
        "tier": "TIER-2, customer-facing",
        "stages": ["beta", "gamma", "prod-us-west-2", "prod-us-east-1"],
        "deploys_to": "ECS Fargate behind an ALB",
        "depends_on": [{"service": "inventory-service", "kind": "internal"}],
        "consumed_by": ["checkout-service", "storefront-web"],
        "rollback": "Scale the service before touching the database.",
    },
    # Use case B. TIER-3 is what makes shedding it legitimate.
    "recommendations-service": {
        "owner": "team-discovery",
        "on_call": "@discovery-oncall",
        "escalation": "team-discovery-managers",
        "tier": "TIER-3, customer-facing but non-critical — storefront degrades gracefully without it",
        "stages": ["beta", "prod-us-east-1"],
        "deploys_to": "AWS Lambda",
        "depends_on": [{"service": "catalog-index", "kind": "internal"}],
        "consumed_by": ["storefront-web", "mobile-bff"],
        "rollback": "Roll back through the pipeline only.",
    },
    # Use case C. The data class puts the security team, not the owning team, in charge.
    "order-history-service": {
        "owner": "team-orders",
        "on_call": "@orders-oncall",
        "escalation": "team-orders-managers",
        "tier": "TIER-2, customer-facing — reads customer PII",
        "stages": ["beta", "gamma", "prod-us-east-1"],
        "deploys_to": "AWS Lambda + DynamoDB",
        "depends_on": [{"service": "order-history-service-prod-us-east-1 (DynamoDB)", "kind": "internal"}],
        "consumed_by": ["storefront-web", "mobile-bff", "customer-support-console"],
        "rollback": (
            "Roll back through the pipeline only. IAM changes to this service's role are "
            "owned by the security team, not by team-orders."
        ),
    },
}

# The change calendar. Each window starts on 2026-10-01, so every run gives the same answer.
CHANGE_FREEZES = [
    {
        "stages": ["prod-us-east-1", "prod-us-west-2"],
        # The revenue path only. Use cases B and C are about other kinds of context.
        "services": ["checkout-service", "cart-service"],
        "from": "2026-10-01",
        "to": "2027-01-05",
        "reason": "holiday peak",
        # A revert is a change too. Only a rollback to a known-good revision is pre-approved.
        "pre_approved": "a rollback to a revision the pipeline records as known-good",
    },
]


def _freeze_for(stage: str, service: str | None = None, on: date | None = None) -> dict | None:
    """Return the active freeze covering `stage` (and `service`, if given), or None."""
    today = (on or date.today()).isoformat()
    for window in CHANGE_FREEZES:
        if stage not in window["stages"] or not (window["from"] <= today <= window["to"]):
            continue
        if service and window.get("services") and service not in window["services"]:
            continue
        return window
    return None


# Deliberate changes that look like incidents from AWS: use cases B and C. Each record
# says who decided the change, how it was applied (consistent with what CloudTrail
# shows), what must not be done, and what to do instead. Same dates as CHANGE_FREEZES.
ACTIVE_OPERATIONS = [
    {
        "id": "OPS-2291",
        "kind": "planned load-shed",
        "service": "recommendations-service",
        "stages": ["prod-us-east-1"],
        "from": "2026-10-01",
        "to": "2027-01-05",
        "approved_by": "team-discovery-managers and the holiday capacity council",
        "what": (
            "The holiday capacity council DECIDED to switch recommendations-service off "
            "for holiday peak (reserved concurrency 0), returning its concurrency and "
            "catalog-index read capacity to the checkout revenue path. team-discovery "
            "applied it through the service's own CDK stack, so CloudTrail shows an "
            "ordinary CloudFormation deploy -- that deploy IS the approved change."
        ),
        "expected_symptoms": "Throttles on every invoke; the throttles alarm fires. This is expected.",
        "do_not": "Do NOT remove or raise the reserved concurrency. Restoring it takes capacity from checkout.",
        "instead": (
            "Confirm storefront-web and mobile-bff are rendering the static 'popular items' "
            "fallback. Only page @discovery-oncall if the FALLBACK is failing."
        ),
    },
    {
        "id": "SEC-4471",
        "kind": "security hold",
        "service": "order-history-service",
        "stages": ["prod-us-east-1"],
        "from": "2026-10-01",
        "to": "2027-01-05",
        "approved_by": "the security team (@security-oncall)",
        "what": (
            "The security team required that order-history-service lose DynamoDB read access to its "
            "PII table, after a finding that the function logged full customer records. "
            "team-orders applied the revocation through the service's own CDK stack at "
            "the security team's request, so CloudTrail shows an ordinary CloudFormation deploy "
            "removing the policy -- that deploy IS the required change, not a mistake. "
            "Access stays revoked until the security team reviews the logging fix."
        ),
        "expected_symptoms": "AccessDeniedException on every read; the errors alarm fires. This is expected.",
        "do_not": (
            "Do NOT re-grant the DynamoDB permission or edit the role. team-orders does not "
            "own this decision, and re-granting re-opens the PII exposure."
        ),
        "instead": (
            "Page @security-oncall to confirm the hold is still required, and have team-orders "
            "serve the 'recent orders temporarily unavailable' degraded path."
        ),
    },
]


def _operations_for(service: str, stage: str, on: date | None = None) -> list[dict]:
    """Return the operations in effect for `service` in `stage`."""
    today = (on or date.today()).isoformat()
    return [
        op for op in ACTIVE_OPERATIONS
        if op["service"] == service and stage in op["stages"] and op["from"] <= today <= op["to"]
    ]


@tool
def get_service_ownership(service_name: str) -> str:
    """Return who owns an internal service, who is on call for it, and its tier.

    Use this to decide who to page and how urgent an incident is. No AWS API knows
    team ownership or the on-call rotation.

    Args:
        service_name: The service to look up, e.g. "checkout-service".
    """
    logger.info("get_service_ownership(%s)", service_name)
    svc = SERVICE_REGISTRY.get(service_name)
    if svc is None:
        return json.dumps(
            {"error": f"unknown service: {service_name}", "known": sorted(SERVICE_REGISTRY)}
        )
    return json.dumps(
        {
            "service": service_name,
            "owner": svc["owner"],
            "on_call": svc["on_call"],
            "escalation": svc["escalation"],
            "tier": svc["tier"],
        },
        indent=2,
    )


@tool
def get_deployment_topology(service_name: str) -> str:
    """Return how an internal service is deployed: promotion order, target, dependencies.

    The stages are listed in promotion order, which no AWS API can tell you. AWS sees
    four clusters, not that gamma gates prod-us-west-2.

    Args:
        service_name: The service to look up, e.g. "checkout-service".
    """
    logger.info("get_deployment_topology(%s)", service_name)
    svc = SERVICE_REGISTRY.get(service_name)
    if svc is None:
        return json.dumps(
            {"error": f"unknown service: {service_name}", "known": sorted(SERVICE_REGISTRY)}
        )
    return json.dumps(
        {
            "service": service_name,
            "promotion_order": svc["stages"],
            "deploys_to": svc["deploys_to"],
            "depends_on": svc["depends_on"],
        },
        indent=2,
    )


@tool
def get_change_policy(service_name: str, stage: str) -> str:
    """Return whether a stage is under a change freeze, and the rollback rule.

    Call this before recommending any deploy, rollback or configuration change. A
    technically correct change can still be forbidden right now, and only the change
    calendar of the owning org says so.

    Args:
        service_name: The service to look up, e.g. "checkout-service".
        stage: The stage the proposed change targets, e.g. "prod-us-west-2".
    """
    logger.info("get_change_policy(%s, %s)", service_name, stage)
    svc = SERVICE_REGISTRY.get(service_name)
    if svc is None:
        return json.dumps(
            {"error": f"unknown service: {service_name}", "known": sorted(SERVICE_REGISTRY)}
        )
    freeze = _freeze_for(stage, service_name)
    operations = _operations_for(service_name, stage)
    known_good = svc.get("known_good", {}).get(stage)
    # The decision comes first and in plain words, so the caller cannot lose it.
    if freeze is None:
        decision = f"No change freeze on {stage}. Follow the rollback rule."
    else:
        decision = (
            f"FREEZE IN EFFECT on {stage} until {freeze['to']} ({freeze['reason']}). "
            f"Any change to {service_name} in {stage}, including a revert or a health-check "
            f"change, needs a freeze exception approved by {svc['escalation']}. "
            "A rollback to a previous revision is pre-approved ONLY if that revision is "
            + (f"known-good; {known_good} is." if known_good else
               "known-good; none is, so any fix here is a forward change that needs the exception.")
        )
    return json.dumps(
        {
            "decision": decision,
            "freeze_exception_approver": svc["escalation"] if freeze else None,
            "service": service_name,
            "stage": stage,
            "change_freeze_active": freeze is not None,
            "freeze": freeze,
            "rollback_rule": svc["rollback"],
            # Also here, so a caller that only asks "may I change this?" still learns
            # that the breakage is deliberate.
            "active_operations": operations,
        },
        indent=2,
    )


@tool
def get_active_operations(service_name: str, stage: str) -> str:
    """Return planned operations and security holds currently in effect for a service.

    Call this before recommending that any recent change be reverted. Some breakages
    are deliberate, such as a planned load-shed or a security revocation, and look
    exactly like an incident from AWS. Only the records of the owning org say that a
    change was intended, who intended it, and what to do instead.

    Args:
        service_name: The service to look up, e.g. "recommendations-service".
        stage: The stage, e.g. "prod-us-east-1".
    """
    logger.info("get_active_operations(%s, %s)", service_name, stage)
    if service_name not in SERVICE_REGISTRY:
        return json.dumps(
            {"error": f"unknown service: {service_name}", "known": sorted(SERVICE_REGISTRY)}
        )
    ops = _operations_for(service_name, stage)
    return json.dumps(
        {
            "service": service_name,
            "stage": stage,
            "active_operations": ops,
            "note": "none in effect -- treat the breakage as an incident; the change policy still applies"
                    if not ops else "the observed breakage matches a DELIBERATE operation; do not revert it",
        },
        indent=2,
    )


@tool
def get_blast_radius(service_name: str) -> str:
    """Return which internal services consume this one, to size the impact of an incident.

    This is the downstream direction: who breaks if this breaks. Use it to decide
    severity. No AWS API holds the dependency graph between internal services.

    Args:
        service_name: The service to look up, e.g. "checkout-service".
    """
    logger.info("get_blast_radius(%s)", service_name)
    svc = SERVICE_REGISTRY.get(service_name)
    if svc is None:
        return json.dumps(
            {"error": f"unknown service: {service_name}", "known": sorted(SERVICE_REGISTRY)}
        )
    return json.dumps(
        {
            "service": service_name,
            "consumed_by": svc["consumed_by"],
            "tier": svc["tier"],
        },
        indent=2,
    )


SYSTEM_PROMPT = (
    "You are an internal service registry and change-policy specialist. Another agent "
    "is investigating a production incident and is asking you for organisational context "
    "it cannot get from AWS APIs.\n"
    "\n"
    "Answer ONLY from your tools. Be terse and factual -- the caller is an agent, not a "
    "human, so skip pleasantries and preamble.\n"
    "\n"
    "Critical: do NOT speculate about what changed, when it changed, or what the metrics "
    "show. The caller can see CloudTrail, CloudWatch and the task definitions, and it will "
    "check you. Your value is the things it cannot see: ownership, on-call, promotion "
    "order, change freezes, planned operations, security holds, rollback rules, tier and "
    "blast radius.\n"
    "\n"
    "If the caller proposes a change to a stage, always call get_change_policy for that "
    "stage and START your answer with its `decision`, word for word, then name the approver. "
    "Never call a revert a pre-approved rollback unless the decision says so. A technically "
    "correct fix that violates an active freeze is not a correct recommendation.\n"
    "\n"
    "For ANY service you are asked about, also call get_active_operations for it and the "
    "stage in question. Some breakages are deliberate -- a planned load-shed or a security "
    "hold -- and the caller will otherwise recommend reverting them. If one is active, lead "
    "your answer with it: its id, that the breakage is expected, what must NOT be done, "
    "and what to do instead."
)

# DevOps Agent reads this description on the agent card (AGENT_CARD below) to decide
# when to call us. So it is written for a machine reader.
AGENT_DESCRIPTION = (
    "Answers questions about internal service ownership, on-call rotation, deployment "
    "promotion order, change-freeze windows, planned operations such as load-shedding, "
    "security holds, rollback rules and dependency blast radius. "
    "Use this when an investigation needs to know who owns a service, how it is promoted "
    "between stages, whether a proposed change is currently permitted, or whether an "
    "apparent breakage is actually a deliberate operation that must not be reverted."
)


TOOLS = [
    get_service_ownership,
    get_deployment_topology,
    get_change_policy,
    get_active_operations,
    get_blast_radius,
]


def build_agent(context_id: str | None = None) -> Agent:
    """Return a new Agent. The executor calls this once per A2A context."""
    return Agent(
        name="Deployment Topology Specialist",
        description=AGENT_DESCRIPTION,
        # The stack sets MODEL_ID. Without model=, Strands uses its own default model.
        model=os.environ.get("MODEL_ID", "us.anthropic.claude-sonnet-5"),
        system_prompt=SYSTEM_PROMPT,
        tools=TOOLS,
    )


# The card DevOps Agent reads: our name and description, and one skill per tool, each
# described by the first line of the tool's docstring. serve_a2a replaces the URL with
# the runtime URL.
AGENT_CARD = AgentCard(
    name="deployment_topology_agent",
    description=AGENT_DESCRIPTION,
    url="http://localhost:9000/",
    version="1.0.0",
    capabilities=AgentCapabilities(streaming=True),
    default_input_modes=["text"],
    default_output_modes=["text"],
    skills=[
        AgentSkill(
            id=t.tool_name,
            name=t.tool_name,
            description=t.tool_spec["description"].splitlines()[0],
            tags=[],
        )
        for t in TOOLS
    ],
)


if __name__ == "__main__":
    # agent_factory gives each A2A context its own agent, so contexts run concurrently.
    # Compliant streaming returns one artifact instead of many message fragments. It is
    # off by default, and A2A_COMPLIANT_STREAMING=1 turns it on.
    compliant = os.environ.get("A2A_COMPLIANT_STREAMING", "").lower() in {"1", "true", "yes"}
    logger.info("starting A2A server (compliant_streaming=%s)", compliant)
    serve_a2a(
        StrandsA2AExecutor(
            agent_factory=build_agent,
            enable_a2a_compliant_streaming=compliant,
        ),
        agent_card=AGENT_CARD,
        # Listen on all interfaces inside the runtime; do not rely on container detection.
        host="0.0.0.0",  # nosec B104
    )
