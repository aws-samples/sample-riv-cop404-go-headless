"""A custom DevOps harness: a Strands Graph of agents, served on the AgentCore Runtime contract.

    uv run agent.py    serve /invocations and /ping on :8080, on your laptop

One question runs through a Strands Graph with two harness agents. The conditional edges of the
graph are the decision tree:

    orchestrator        Claude Sonnet 5. Reads the private logs with the logs_ tools, then asks
                        the AWS DevOps Agent about the AWS side with the devops_ tools. Returns
                        a Diagnosis: the cause, the log evidence, what the DevOps Agent found,
                        and a proposed fix (or none).
    security_review     Claude Opus 5.5, the larger model. Reviews the DevOps Agent's findings
                        and the proposed fix. Returns a Review: APPROVE, APPROVE_WITH_CONDITIONS
                        or REJECT, with findings and conditions.

    orchestrator --(a fix is proposed)--> security_review
    security_review --(REJECT, first time)--> orchestrator     revise the fix once
    decide() turns the last Diagnosis and Review into one of four decisions, and
    final_response() writes the answer from them.

The DevOps Agent is a remote agent. Strands' MCPClient reaches its managed MCP endpoint, and the
AWS library mcp-proxy-for-aws signs each request with SigV4. It is on when AGENT_SPACE_ID is set.
Neither harness agent gets the shell or file tools.

Payloads:
    {"prompt": "..."}       run the graph and stream the steps, tool calls and the final answer
    {"command": "state"}    return the models, tools, loop cycles and tokens
"""

import asyncio
import os
import sys
from pathlib import Path
from typing import Literal

from bedrock_agentcore.runtime import BedrockAgentCoreApp
from mcp_proxy_for_aws.client import aws_iam_streamablehttp_client
from pydantic import BaseModel, Field
from strands.hooks import BeforeToolCallEvent
from strands.multiagent import GraphBuilder
from strands.multiagent.graph import GraphState
from strands.tools.mcp import MCPClient
from strands_harness import create_harness

HERE = Path(__file__).resolve().parent

# Claude Sonnet 5 runs the orchestrator, which makes many short tool calls. Claude Opus 5.5,
# the larger model, runs the security reviewer, which makes one careful judgment per call.
# Both are us cross-Region inference profiles. deploy.py allows these two and nothing else.
ORCHESTRATOR_MODEL = "us.anthropic.claude-sonnet-5"
REVIEWER_MODEL = "us.anthropic.claude-opus-5-5"

# The private-logs MCP server, started as a child process with this same Python. Its tools
# arrive prefixed with the server name: logs_list_services, logs_search_logs, and so on.
LOGS_MCP = {
    "logs": {"command": sys.executable, "args": [str(HERE / "logs_mcp.py")]},
}

# The AWS DevOps Agent's managed MCP endpoint. deploy.py sets AGENT_SPACE_ID to the id of
# one Agent Space. In SigV4 mode each tool call names its Agent Space, so pin_agent_space()
# below sets it on every call instead of trusting the model to pick the right one.
AGENT_SPACE_ID = os.environ.get("AGENT_SPACE_ID")
DEVOPS_REGION = os.environ.get("DEVOPS_AGENT_REGION", "us-east-1")
# The investigation tools: start one, poll its task, then read its findings.
DEVOPS_TOOLS = ["investigate", "get_task", "list_executions", "list_journal_records"]
# An investigation runs 5 to 8 minutes. pace_polling() waits this long before each get_task
# call, so the model checks about 15 times instead of hundreds.
POLL_SECONDS = 30

# The reviewer may send a fix back once. A second REJECT goes to a human.
MAX_REVIEWS = 2


class Diagnosis(BaseModel):
    """What the orchestrator found. The graph passes it to the reviewer as JSON."""

    cause: str = Field(description="The most likely cause, in one or two sentences.")
    evidence: list[str] = Field(description="Private log lines that support the cause, with their times.")
    devops_agent_findings: str = Field(
        description="What the AWS DevOps Agent said about the AWS side, or why it was unavailable.")
    proposed_fix: str | None = Field(
        description="The smallest safe change that fixes the cause, or null when no change is needed.")
    rollback: str | None = Field(description="How to undo the fix, or null when there is no fix.")


class Review(BaseModel):
    """The security reviewer's verdict on the DevOps Agent's findings and the proposed fix."""

    verdict: Literal["APPROVE", "APPROVE_WITH_CONDITIONS", "REJECT"]
    findings: list[str] = Field(description="One short line for each security finding.")
    conditions: list[str] = Field(description="What must be true before the fix is applied.")


def devops_mcp() -> list:
    """Return the DevOps Agent MCP client as a tool provider, or [] without an Agent Space."""
    if not AGENT_SPACE_ID:
        return []
    return [MCPClient(
        lambda: aws_iam_streamablehttp_client(
            endpoint=f"https://connect.aidevops.{DEVOPS_REGION}.api.aws/mcp",
            aws_service="aidevops",
            aws_region=DEVOPS_REGION,
            timeout=120,  # the guide asks for 120 seconds; a chat answer takes 5 to 30
        ),
        prefix="devops",  # the tools arrive as devops_investigate, devops_get_task, ...
        tool_filters={"allowed": DEVOPS_TOOLS},
        startup_timeout=60,
    )]


async def pin_agent_space(event: BeforeToolCallEvent) -> None:
    """Send every DevOps Agent tool call to the configured Agent Space, and pace the polling."""
    name = event.tool_use["name"]
    if name.startswith("devops_"):
        event.tool_use["input"]["agent_space_id"] = AGENT_SPACE_ID
    if name == "devops_get_task":
        await asyncio.sleep(POLL_SECONDS)


ORCHESTRATOR_INSTRUCTIONS = """\
You are the on-call DevOps orchestrator. Find the cause of an operational problem and propose
the smallest safe fix.

1. In your FIRST turn, call devops_investigate together with logs_recent_errors, so the
   investigation of the AWS side runs while you read the logs. Give it a short title that
   names the symptom and the time window, and priority HIGH. Keep the task id it returns.
2. Read the private application logs with the logs_ tools. They show what the code did.
3. Call devops_get_task with the task id until its status is COMPLETED or FAILED. Each call
   already waits 30 seconds. Stop after 16 calls and report the investigation as unfinished.
4. When it completed, call devops_list_executions with the task id to get the execution id,
   then devops_list_journal_records with that id to read the findings.
5. Return a Diagnosis. Quote log lines with their times as evidence. Report what the DevOps
   Agent found, or that it was unavailable. Set proposed_fix to null when no change is needed.

A security reviewer checks your Diagnosis. When your input contains its REJECT review, revise
the fix so that it answers every finding, and return a new Diagnosis.
Never repeat personal data from the logs, such as an email address or a card number."""

REVIEWER_INSTRUCTIONS = """\
You are a security reviewer for operational changes. You receive a Diagnosis as JSON: the
cause, the private log evidence, the findings of the AWS DevOps Agent, and a proposed fix.
Check the DevOps Agent's findings and the fix for these risks: wider permissions than the fix
needs, secrets or personal data in logs or in the answer, configuration that weakens
authentication or encryption, a change that cannot be rolled back, and a fix that the evidence
does not support. Return a Review. Use REJECT only when the fix must not be applied as written."""

reviewer = create_harness(
    model=REVIEWER_MODEL,
    instructions=REVIEWER_INSTRUCTIONS,
    builtin_tools=[],  # it judges what it is given and reaches nothing else
    structured_output_model=Review,
    session=False,
    memory=False,
    skills=False,
    interventions=None,
    callback_handler=None,
    name="security_review",
)

orchestrator = create_harness(
    model=ORCHESTRATOR_MODEL,
    instructions=ORCHESTRATOR_INSTRUCTIONS,
    builtin_tools=[],  # no shell and no file tools on the runtime
    tools=devops_mcp(),
    mcp_servers=LOGS_MCP,
    structured_output_model=Diagnosis,
    session=False,  # one runtime session is one microVM, so the agent object is the session
    memory=False,
    skills=False,
    interventions=None,  # headless: an approval prompt here would never be answered
    callback_handler=None,  # no terminal in the runtime, so do not print the stream
    name="orchestrator",
)
orchestrator.hooks.add_callback(BeforeToolCallEvent, pin_agent_space)


# The decision tree. The edge conditions and final_response() read the same three helpers.

def diagnosis(state: GraphState) -> Diagnosis | None:
    result = state.results.get("orchestrator")
    return getattr(result.result, "structured_output", None) if result else None


def review(state: GraphState) -> Review | None:
    result = state.results.get("security_review")
    return getattr(result.result, "structured_output", None) if result else None


def reviews(state: GraphState) -> int:
    return sum(node.node_id == "security_review" for node in state.execution_order)


def fix_proposed(state: GraphState) -> bool:
    found = diagnosis(state)
    return bool(found and found.proposed_fix)


def rejected_once(state: GraphState) -> bool:
    verdict = review(state)
    return bool(verdict and verdict.verdict == "REJECT" and reviews(state) < MAX_REVIEWS)


def decide(state: GraphState) -> str:
    """Return no_change, apply, apply_with_conditions or escalate."""
    found, verdict = diagnosis(state), review(state)
    if found is None:
        return "escalate"  # the orchestrator returned nothing usable
    if not found.proposed_fix:
        return "no_change"
    if verdict is None or state.execution_order[-1].node_id != "security_review":
        return "escalate"  # a fix that no review covers is never applied
    return {"APPROVE": "apply", "APPROVE_WITH_CONDITIONS": "apply_with_conditions"}.get(
        verdict.verdict, "escalate")


DECISIONS = {
    "no_change": "No change is needed. The findings are below.",
    "apply": "Safe to apply. The security reviewer approved the fix.",
    "apply_with_conditions": "Apply the fix only after the conditions below are met.",
    "escalate": "Do not apply the fix. A human must decide, because the security review did not approve it.",
}


def final_response(state: GraphState) -> str:
    """Write the answer from the decision, the last Diagnosis and the last Review."""
    decision, found, verdict = decide(state), diagnosis(state), review(state)
    lines = [f"## Decision: {decision}", DECISIONS[decision], ""]
    if found:
        lines += ["## Cause", found.cause, "", "## Evidence from the private logs"]
        lines += [f"- {line}" for line in found.evidence]
        lines += ["", "## AWS DevOps Agent", found.devops_agent_findings, ""]
        if found.proposed_fix:
            lines += ["## Proposed fix", found.proposed_fix, ""]
            lines += ["## Rollback", found.rollback or "None given.", ""]
    if verdict and found and found.proposed_fix:
        lines += [f"## Security review: {verdict.verdict} (review {reviews(state)} of {MAX_REVIEWS})"]
        lines += [f"- {finding}" for finding in verdict.findings]
        if verdict.conditions:
            lines += ["", "Conditions:"] + [f"- {condition}" for condition in verdict.conditions]
    return "\n".join(lines)


builder = GraphBuilder()
builder.add_node(orchestrator, "orchestrator")
builder.add_node(reviewer, "security_review")
builder.add_edge("orchestrator", "security_review", condition=fix_proposed)
builder.add_edge("security_review", "orchestrator", condition=rejected_once)
builder.set_entry_point("orchestrator")
builder.set_max_node_executions(2 * MAX_REVIEWS)  # a backstop for the one revision cycle
builder.set_execution_timeout(1800)  # an investigation alone takes 5 to 8 minutes
graph = builder.build()

app = BedrockAgentCoreApp()


def state() -> dict:
    """Return the models, tools and usage that the runtime holds for this session."""
    agents = {"orchestrator": orchestrator, "security_review": reviewer}
    return {
        "type": "state",
        "models": {"orchestrator": ORCHESTRATOR_MODEL, "security_review": REVIEWER_MODEL},
        "tools": sorted(orchestrator.tool_names),
        "messages": orchestrator.messages,
        "cycles": sum(a.event_loop_metrics.cycle_count for a in agents.values()),
        "tokens": {"totalTokens": sum(
            a.event_loop_metrics.accumulated_usage.get("totalTokens", 0) for a in agents.values())},
    }


@app.entrypoint
async def invoke(payload: dict):
    """Stream {"node": id} per step, {"tool": name} per tool call, then the final answer."""
    if payload.get("command") == "state":
        yield state()
        return
    async for event in graph.stream_async(payload["prompt"]):
        if event.get("type") == "multiagent_node_start":
            yield {"node": event["node_id"]}
        elif event.get("type") == "multiagent_node_stream":
            inner = event["event"].get("event", {})
            start = inner.get("contentBlockStart", {}).get("start", {})
            if "toolUse" in start and start["toolUse"]["name"] not in ("Diagnosis", "Review"):
                yield {"tool": start["toolUse"]["name"]}
    yield {"decision": decide(graph.state)}
    yield final_response(graph.state)


if __name__ == "__main__":
    # Explicit, because the SDK binds 0.0.0.0 only when it detects Docker and otherwise
    # falls back to 127.0.0.1, which the runtime cannot reach.
    app.run(host="0.0.0.0")  # nosec B104
