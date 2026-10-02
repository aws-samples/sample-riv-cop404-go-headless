"""A custom DevOps harness: three agents served on the AgentCore Runtime contract.

    uv run agent.py    serve /invocations and /ping on :8080, on your laptop

The orchestrator is the agent you talk to. It answers an operational question by combining
two views that no single agent has:

    logs_*              the private application logs, from the local MCP server in
                        logs_mcp.py. The data is mocked for now.
    devops_*            the AWS DevOps Agent, a remote agent behind its managed MCP
                        endpoint. It sees your AWS resources: alarms, deployments,
                        topology. Strands' MCPClient connects to it, and the AWS library
                        mcp-proxy-for-aws signs each request with SigV4. It is on when
                        AGENT_SPACE_ID is set.
    security_review     a second harness agent on a larger model, Claude Opus 5.5. The
                        orchestrator must ask it before it proposes a change.

The orchestrator and the reviewer are create_harness() agents, so each one gets the Strands
loop, context management and the harness contract. Neither gets the shell or file tools: an
operations agent that can run commands on the runtime is a risk this chapter does not need.

Payloads:
    {"prompt": "..."}       run the orchestrator and stream its reply and tool calls
    {"command": "state"}    return the models, tools, history, loop cycles and tokens
"""

import os
import sys
from pathlib import Path

from bedrock_agentcore.runtime import BedrockAgentCoreApp
from mcp_proxy_for_aws.client import aws_iam_streamablehttp_client
from strands.hooks import BeforeToolCallEvent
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
DEVOPS_TOOLS = ["chat", "list_recommendations", "get_recommendation"]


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
        prefix="devops",  # the tools arrive as devops_chat, devops_list_recommendations, ...
        tool_filters={"allowed": DEVOPS_TOOLS},
        startup_timeout=60,
    )]


def pin_agent_space(event: BeforeToolCallEvent) -> None:
    """Send every DevOps Agent tool call to the configured Agent Space."""
    if event.tool_use["name"].startswith("devops_"):
        event.tool_use["input"]["agent_space_id"] = AGENT_SPACE_ID

ORCHESTRATOR_INSTRUCTIONS = """\
You are the on-call DevOps orchestrator. Find the cause of an operational problem and
propose the smallest safe fix.

1. Read the private application logs with the logs_ tools. They show what the code did.
2. Ask devops_chat about the AWS side: alarms, recent deployments, resource health, and
   topology. It cannot see the private logs, so give it the times and names you found.
   Ask it at most twice, with one specific question each time, because each call is slow.
   Check devops_list_recommendations for mitigations the DevOps Agent already proposed.
3. Before you propose any change to code, configuration, infrastructure or permissions,
   send the proposal and the evidence to security_review. Include its verdict in your answer.

Answer with the cause, the evidence (quote log lines with their times), the proposed fix,
and the security verdict. Say plainly when a tool was unavailable or the evidence is thin.
Never repeat personal data from the logs, such as an email address or a card number."""

REVIEWER_INSTRUCTIONS = """\
You are a security reviewer for operational changes. You receive a proposed change and the
evidence behind it. Check it for these risks: wider permissions than the fix needs, secrets
or personal data in logs, configuration that weakens authentication or encryption, and a
change that cannot be rolled back. Reply with APPROVE, APPROVE WITH CONDITIONS, or REJECT on
the first line, then one line for each finding, then the conditions, if any. Be brief."""

reviewer = create_harness(
    model=REVIEWER_MODEL,
    instructions=REVIEWER_INSTRUCTIONS,
    builtin_tools=[],  # it judges what it is given and reaches nothing else
    session=False,
    memory=False,
    skills=False,
    interventions=None,
    callback_handler=None,
    name="security_review",
    description="Security review of a proposed operational change. Send the change and its "
    "evidence. Returns APPROVE, APPROVE WITH CONDITIONS, or REJECT with findings.",
)

orchestrator = create_harness(
    model=ORCHESTRATOR_MODEL,
    instructions=ORCHESTRATOR_INSTRUCTIONS,
    builtin_tools=[],  # no shell and no file tools on the runtime
    tools=[reviewer.as_tool()] + devops_mcp(),
    mcp_servers=LOGS_MCP,
    session=False,  # one runtime session is one microVM, so the agent object is the session
    memory=False,
    skills=False,
    interventions=None,  # headless: an approval prompt here would never be answered
    callback_handler=None,  # no terminal in the runtime, so do not print the stream
)
orchestrator.hooks.add_callback(BeforeToolCallEvent, pin_agent_space)

app = BedrockAgentCoreApp()


def state() -> dict:
    """Return the harness state that the runtime holds for this session."""
    metrics = orchestrator.event_loop_metrics
    return {
        "type": "state",
        "models": {"orchestrator": ORCHESTRATOR_MODEL, "security_review": REVIEWER_MODEL},
        "tools": sorted(orchestrator.tool_names),
        "messages": orchestrator.messages,
        "cycles": metrics.cycle_count,
        "tokens": dict(metrics.accumulated_usage),
    }


@app.entrypoint
async def invoke(payload: dict):
    """Stream the orchestrator's reply, with one {"tool": name} chunk per tool call."""
    if payload.get("command") == "state":
        yield state()
        return
    async for event in orchestrator.stream_async(payload["prompt"]):
        start = event.get("event", {}).get("contentBlockStart", {}).get("start", {})
        if "toolUse" in start:
            yield {"tool": start["toolUse"]["name"]}
        elif "data" in event:
            yield event["data"]


if __name__ == "__main__":
    # Explicit, because the SDK binds 0.0.0.0 only when it detects Docker and otherwise
    # falls back to 127.0.0.1, which the runtime cannot reach.
    app.run(host="0.0.0.0")  # nosec B104
