"""A Strands tool that asks the AWS DevOps Agent operational questions over A2A.

AWS DevOps Agent is an AWS service that investigates incidents, checks resource health, and
answers operational questions about an AWS account. It exposes a remote Agent-to-Agent (A2A)
v1.0 endpoint, so one agent can send it a message and read its reply
([A2A integration](https://docs.aws.amazon.com/devopsagent/latest/userguide/connecting-to-devops-agent-remote-servers-integrating-with-the-devops-agent-a2a-server.html)).

This file signs each request with AWS SigV4, the same credential-based scheme agent.py uses
for the AWS MCP endpoint. There are no bearer tokens and no API keys here. The signing
service is `aidevops`, and the default boto3 credential chain provides the credentials.

    uv run devops.py "why is the checkout service throwing 5xx?"   ask the agent, print reply
    uv run devops.py --card                                        print the agent card

The endpoint, the signing service, the Region, and the tenant are configurable, because the
target Agent Space is account-specific:

    DEVOPS_AGENT_URL       A2A base URL, default https://connect.aidevops.{region}.api.aws/a2a
    DEVOPS_AGENT_SERVICE   SigV4 signing service, default aidevops
    DEVOPS_AGENT_REGION    Region of the Agent Space, default us-east-1
    AGENT_SPACE_ID         Agent Space id or name, sent as X-Agent-Space-Id (required).
                           A name such as "Workshop Demos GA" is looked up once with
                           devops-agent ListAgentSpaces. DEVOPS_AGENT_SPACE_ID also works.
    DEVOPS_AGENT_TENANT    A2A tenant, default chat (the other value is investigation)

The `aidevops` signing service and the `aidevops:SendMessage` IAM action are confirmed from
the user guide. The exact A2A URL and the tenant field were confirmed against the live agent
card: the message endpoint is `<base>/a2a/message:send`, and the card's two interfaces carry
`tenant` values `chat` (fast conversational answers) and `investigation` (5 to 8 minute root
cause analysis). A live SigV4-signed `message:send` against this account reached the service
and returned HTTP 400 "Agent space not resolved", which proves the signing and the request
shape and shows the one value you must supply: the Agent Space id. Without it, an A2A + SigV4
request cannot resolve the Agent Space, so `devops_tools()` returns [] until you set
`AGENT_SPACE_ID`. A runtime role also needs `aidevops:CreateChat` on the Agent Space: without
it the service answers HTTP 500 AccessDeniedException, and CloudTrail shows the denial.
"""

import json
import os
import re
import sys
import uuid

import boto3
import httpx
from botocore.auth import SigV4Auth
from botocore.exceptions import BotoCoreError, ClientError
from botocore.awsrequest import AWSRequest

import telemetry

# The A2A v1.0 protocol version. The server rejects a request that omits this header or sends
# another value with HTTP 400. This is the Major.Minor form the spec and the service require.
A2A_VERSION = "1.0"

# The SigV4 signing service of the AWS DevOps Agent remote endpoints. The MCP configuration in
# the user guide passes `--service aidevops`, and the IAM action is `aidevops:SendMessage`.
DEFAULT_SERVICE = "aidevops"

# The A2A tenant to route to. The live agent card exposes two interfaces at the same URL, one
# per tenant: `chat` answers in seconds, `investigation` runs a 5 to 8 minute root cause
# analysis. The A2A spec says the client must echo the selected interface's tenant in each
# request. `chat` is the default because it returns inside one request.
DEFAULT_TENANT = "chat"

# A request may sit open for minutes. Investigations run 5 to 8 minutes, and the guide tells
# clients to set a timeout of at least 120 seconds. This ceiling stays under the 300 second
# limit the task sets, and the chat skill answers in 5 to 30 seconds.
TIMEOUT_SECONDS = 300.0

# The content type of the A2A HTTP+JSON binding. The server sends its replies with the same
# type.
A2A_CONTENT_TYPE = "application/a2a+json"


# The Region of the Agent Space. It is not the Region of the runtime, which is why the
# boto3 session Region is not used here: the factory runs in us-west-2 and the Agent Spaces
# live in us-east-1.
DEFAULT_REGION = "us-east-1"

UUID_PATTERN = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
_SPACE_IDS: dict[str, str] = {}  # name -> id, so a name is looked up once per process


def _region() -> str:
    """Return the Region to sign for and to build the default endpoint from."""
    return os.environ.get("DEVOPS_AGENT_REGION") or DEFAULT_REGION


def resolve_space_id(value: str, region: str | None = None) -> str:
    """Return the Agent Space id for an id or a name. Raise ValueError for an unknown name."""
    value = value.strip()
    if UUID_PATTERN.match(value):
        return value
    if value not in _SPACE_IDS:
        client = boto3.client("devops-agent", region_name=region or _region())
        spaces = client.list_agent_spaces().get("agentSpaces", [])
        found = [s["agentSpaceId"] for s in spaces if s.get("name") == value]
        if not found:
            names = ", ".join(sorted(s.get("name", "") for s in spaces))
            raise ValueError(f"no Agent Space named {value!r} in {region or _region()}: {names}")
        _SPACE_IDS[value] = found[0]
    return _SPACE_IDS[value]


def space_id() -> str | None:
    """Return the configured Agent Space id, from AGENT_SPACE_ID or DEVOPS_AGENT_SPACE_ID."""
    value = os.environ.get("AGENT_SPACE_ID") or os.environ.get("DEVOPS_AGENT_SPACE_ID")
    return resolve_space_id(value) if value else None


def _base_url(region: str) -> str:
    """Return the A2A base URL, from the environment or the confirmed default.

    The message endpoints live under `/a2a`, confirmed against the live agent card. The
    default keeps that suffix; override DEVOPS_AGENT_URL with a full A2A base if the account
    uses a different host.
    """
    return os.environ.get(
        "DEVOPS_AGENT_URL", f"https://connect.aidevops.{region}.api.aws/a2a"
    ).rstrip("/")


def _card_url(region: str) -> str:
    """Return the agent card URL, which lives at the host root, not under the A2A base.

    The card is served at `<host>/.well-known/agent-card.json`, so this drops any path from
    the A2A base and appends the well-known path.
    """
    base = _base_url(region)
    scheme, _, rest = base.partition("://")
    host = rest.split("/", 1)[0]
    return f"{scheme}://{host}/.well-known/agent-card.json"


def _tenant() -> str:
    """Return the A2A tenant to route to (chat or investigation)."""
    return os.environ.get("DEVOPS_AGENT_TENANT", DEFAULT_TENANT)


def _service() -> str:
    """Return the SigV4 signing service name."""
    return os.environ.get("DEVOPS_AGENT_SERVICE", DEFAULT_SERVICE)


def _signed_headers(method: str, url: str, service: str, region: str, body: bytes | None,
                    extra: dict[str, str]) -> dict[str, str]:
    """Return the headers for one request, including the SigV4 signature.

    Only the headers passed to add_auth are covered by the signature, so build the full header
    set first, sign it, then send exactly what was signed. This is the same botocore SigV4Auth
    pattern telemetry.py uses for the CloudWatch OTLP endpoints.

    Args:
        method: the HTTP method, such as GET or POST.
        url: the full request URL.
        service: the SigV4 signing service, such as aidevops.
        region: the Region to sign for.
        body: the request body bytes, or None for a body-less request such as the agent card.
        extra: headers to sign in addition to the AWS ones, such as A2A-Version.

    Returns:
        The signed header set to send with the request.
    """
    credentials = boto3.Session().get_credentials()
    if credentials is None:
        raise RuntimeError(
            "no AWS credentials found. Configure them in your terminal, for example with "
            "aws sso login, then retry."
        )
    request = AWSRequest(method=method, url=url, data=body, headers=dict(extra))
    SigV4Auth(credentials, service, region).add_auth(request)
    return dict(request.headers)


def _agent_space_headers() -> dict[str, str]:
    """Return the X-Agent-Space-Id header when an Agent Space id is set, else an empty dict.

    With SigV4, the server resolves the Agent Space from this header. Without it, an A2A
    request fails with HTTP 400 "Agent space not resolved from credentials".
    """
    space = space_id()
    return {"X-Agent-Space-Id": space} if space else {}


def get_agent_card() -> dict:
    """Fetch and return the DevOps Agent A2A agent card.

    The card is served at /.well-known/agent-card.json and describes the agent's identity,
    skills, and capabilities. The same SigV4 credentials that invoke the agent fetch the card.

    Returns:
        The agent card as a dict.
    """
    region = _region()
    service = _service()
    url = _card_url(region)
    headers = _signed_headers(
        "GET", url, service, region, None,
        {"Accept": "application/json", **_agent_space_headers()},
    )
    with httpx.Client(timeout=TIMEOUT_SECONDS) as client:
        response = client.get(url, headers=headers)
        response.raise_for_status()
        return response.json()


def _text_from_parts(parts: list) -> str:
    """Join the text of every text part in one message or artifact.

    A2A v1.0 dropped the `kind` discriminator, so a text part is `{"text": "..."}`. This reads
    that shape and ignores file and data parts, which the chat skill does not return.
    """
    texts = []
    for part in parts or []:
        if isinstance(part, dict) and isinstance(part.get("text"), str):
            texts.append(part["text"])
    return "\n".join(texts)


def _reply_text(result: dict) -> str:
    """Return the agent's text reply from a SendMessage result.

    SendMessage returns either a direct message or a task. A task carries its output in
    artifacts, and its status may also carry a message, such as a request for more input. This
    reads all three shapes and falls back to the raw JSON when none of them holds text.

    Args:
        result: the `result`/`task`/`message` object from the A2A response body.

    Returns:
        The agent's text, or a readable fallback when no text part is present.
    """
    # A direct message response: {"message": {"parts": [...]}}.
    message = result.get("message")
    if isinstance(message, dict):
        text = _text_from_parts(message.get("parts"))
        if text:
            return text

    # A task response: {"task": {"artifacts": [...], "status": {...}}}.
    task = result.get("task") or (result if "status" in result or "artifacts" in result else None)
    if isinstance(task, dict):
        pieces = []
        for artifact in task.get("artifacts") or []:
            pieces.append(_text_from_parts(artifact.get("parts")))
        status = task.get("status") or {}
        state = status.get("state")
        status_message = status.get("message")
        if isinstance(status_message, dict):
            pieces.append(_text_from_parts(status_message.get("parts")))
        text = "\n".join(piece for piece in pieces if piece)
        if text:
            if state and state not in ("TASK_STATE_COMPLETED",):
                return f"[{state}] {text}"
            return text
        if state:
            return f"the agent returned task state {state} with no text output."

    return "the agent returned no text. Raw result: " + json.dumps(result)[:2000]


def ask_devops_agent(message: str, context_id: str | None = None) -> str:
    """Send one message to the AWS DevOps Agent over A2A and return its text reply.

    The request is a SendMessage call on the A2A v1.0 HTTP+JSON binding, signed with SigV4. It
    is blocking, so the server waits until the task reaches a terminal or interrupted state
    before it answers.

    Args:
        message: the operational question or instruction for the agent.
        context_id: an optional A2A context id to continue an earlier conversation. Pass the
            value the previous reply belonged to; omit it to start a new conversation.

    Returns:
        The agent's text reply, or a clear one-line error message when the request fails.
    """
    region = _region()
    service = _service()
    url = f"{_base_url(region)}/message:send"

    payload: dict = {
        "message": {
            "role": "ROLE_USER",
            "parts": [{"text": message}],
            "messageId": str(uuid.uuid4()),
        }
    }
    tenant = _tenant()
    if tenant:
        # The A2A spec says the client MUST set `tenant` to the selected interface's value.
        payload["tenant"] = tenant
    if context_id:
        payload["message"]["contextId"] = context_id
    body = json.dumps(payload).encode("utf-8")

    headers = _signed_headers(
        "POST", url, service, region, body,
        {
            "Content-Type": A2A_CONTENT_TYPE,
            "Accept": A2A_CONTENT_TYPE,
            "A2A-Version": A2A_VERSION,
            **_agent_space_headers(),
        },
    )

    try:
        with httpx.Client(timeout=TIMEOUT_SECONDS) as client:
            response = client.post(url, content=body, headers=headers)
    except httpx.TimeoutException:
        return (
            f"the DevOps Agent did not answer within {int(TIMEOUT_SECONDS)}s. An investigation "
            f"can take 5 to 8 minutes, so try the chat skill or a narrower question."
        )
    except httpx.HTTPError as error:
        return f"the DevOps Agent request failed to send: {error}"

    if response.status_code >= 400:
        # The A2A binding returns errors as a google.rpc.Status JSON object. Surface the reason
        # and the message so the caller sees, for example, a missing Agent Space id or an
        # unsupported protocol version, rather than a bare status code.
        detail = response.text[:500]
        try:
            error = response.json().get("error", {})
            reason = ""
            for item in error.get("details", []):
                if isinstance(item, dict) and item.get("reason"):
                    reason = f" ({item['reason']})"
                    break
            if error:
                detail = f"{error.get('message', detail)}{reason}"
        except ValueError:
            pass
        return f"the DevOps Agent returned HTTP {response.status_code}: {detail}"

    try:
        data = response.json()
    except ValueError:
        return f"the DevOps Agent returned a non-JSON response: {response.text[:500]}"

    # A JSON-RPC style error, when the binding wraps errors that way.
    if isinstance(data, dict) and "error" in data and "result" not in data:
        error = data["error"]
        return f"the DevOps Agent returned an error: {error.get('message', json.dumps(error)[:500])}"

    result = data.get("result", data) if isinstance(data, dict) else {}
    return _reply_text(result)


try:
    from strands import tool

    @tool
    def devops_agent(question: str, context_id: str | None = None) -> str:
        """Ask the AWS DevOps Agent an operational question about the running AWS system.

        Use this for questions about live operations rather than about the code in the
        workspace: a deployment or its status, an incident or outage, a CloudWatch alarm, the
        health of an AWS resource, error rates, latency, cost spikes, or the topology of a
        service. The agent investigates the account and answers. It does not read or change
        the files in this workspace.

        Args:
            question: the operational question, in plain words.
            context_id: pass the context id from an earlier reply to continue that
                conversation; omit it to start fresh.

        Returns:
            The agent's answer as text.
        """
        return ask_devops_agent(question, context_id)

except ImportError:  # strands is always present in this project; guard keeps import-time safe
    devops_agent = None  # type: ignore[assignment]


def devops_tools() -> list:
    """Return [devops_agent] when the DevOps Agent is usable, otherwise [] with a logged reason.

    The tool is usable when strands imported, an endpoint is resolvable, and an Agent Space id
    is set. The Agent Space id is required because the A2A + SigV4 path cannot resolve the
    Agent Space without the X-Agent-Space-Id header. This mirrors aws_tools() in agent.py: a
    factory without this tool is still a factory.
    """
    if devops_agent is None:
        telemetry.log("devops agent tool unavailable", reason="strands tool import failed")
        return []
    try:
        space = space_id()
    except (ValueError, BotoCoreError, ClientError) as error:
        telemetry.log("devops agent tool unavailable", reason=str(error))
        return []
    if not space:
        telemetry.log(
            "devops agent tool unavailable",
            reason="AGENT_SPACE_ID is not set; SigV4 needs an Agent Space id",
        )
        return []
    telemetry.log(
        "devops agent tool ready",
        endpoint=_base_url(_region()),
        region=_region(),
        service=_service(),
        agent_space=space,
    )
    return [devops_agent]


if __name__ == "__main__":
    telemetry.start("devops")
    if len(sys.argv) >= 2 and sys.argv[1] == "--card":
        print(json.dumps(get_agent_card(), indent=2), flush=True)
    elif len(sys.argv) >= 2:
        print(ask_devops_agent(" ".join(sys.argv[1:])), flush=True)
    else:
        print('usage: uv run devops.py "question"   |   uv run devops.py --card', flush=True)
    telemetry.flush()
