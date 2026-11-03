"""Hand AWS DevOps Agent a task over A2A, and poll it until it finishes.

    uv run a2a_delegate.py                      # the default question
    QUESTION="..." uv run a2a_delegate.py

DevOps Agent serves its own A2A endpoint in each Region, so this direction needs no
registration. Requests are SigV4-signed with your credentials, as the `aidevops`
service, the callee:

    GET   https://connect.aidevops.{region}.api.aws/.well-known/agent-card.json
    POST  https://connect.aidevops.{region}.api.aws/a2a/*

Every request carries `A2A-Version: 1.0`, without which the server answers HTTP 400,
and `X-Agent-Space-Id`, which names the Agent Space under SigV4. The `tenant` field picks
the skill: `chat` answers at once, and `investigation` returns a task that runs for minutes.
A chat task is a thread: send its id back and DevOps Agent continues the conversation.
"""

from __future__ import annotations

import json
import os
import time
import uuid

import boto3
import httpx
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest
from botocore.exceptions import ClientError

from region import CHAPTER_REGION

REGION = os.environ.get("DEVOPS_AGENT_REGION", os.environ.get("AWS_REGION", CHAPTER_REGION))
HOST = f"https://connect.aidevops.{REGION}.api.aws"
SIGNING_SERVICE = "aidevops"
A2A_VERSION = "1.0"

TERMINAL_STATES = {"completed", "failed", "canceled", "cancelled", "rejected"}
# A chat turn can run tools for minutes, so it waits longer than a poll does.
CHAT_TIMEOUT = 300.0

# The operator web app lists a chat only for the person who started it. It signs in as the
# Agent Space's operator role, with session name "<your role id>-<your session name>". With
# OPERATOR_ROLE_ARN set, chat turns are signed the same way, so each chat lands in your list.
OPERATOR_ROLE_ARN = os.environ.get("OPERATOR_ROLE_ARN")
_operator: dict = {}


def _credentials(as_operator: bool):
    """Your own credentials, or the operator role's as the web app would use them for you."""
    if not (as_operator and OPERATOR_ROLE_ARN):
        return boto3.Session().get_credentials()
    if _operator.get("expires", 0) < time.time() + 300:
        sts = boto3.client("sts", region_name=REGION)
        session_name = sts.get_caller_identity()["UserId"].replace(":", "-")[:64]
        try:
            assumed = sts.assume_role(RoleArn=OPERATOR_ROLE_ARN, RoleSessionName=session_name)
        except ClientError as error:
            raise SystemExit(f"cannot sign chats as the operator role ({error}); deploy with "
                             "--chat-as <your role ARN>, or unset OPERATOR_ROLE_ARN") from error
        creds = assumed["Credentials"]
        _operator.update(expires=creds["Expiration"].timestamp(), session=boto3.Session(
            aws_access_key_id=creds["AccessKeyId"], aws_secret_access_key=creds["SecretAccessKey"],
            aws_session_token=creds["SessionToken"]))
    return _operator["session"].get_credentials()


def _signed_headers(method: str, url: str, body: str, agent_space_id: str,
                    as_operator: bool = False) -> dict[str, str]:
    """Return the headers of a request signed with SigV4 for the aidevops service."""
    headers = {
        "A2A-Version": A2A_VERSION,
        "X-Agent-Space-Id": agent_space_id,
        "Accept": "application/json",
    }
    if body:
        headers["Content-Type"] = "application/json"

    request = AWSRequest(method=method, url=url, data=body or None, headers=headers)
    credentials = _credentials(as_operator)
    if credentials is None:
        raise SystemExit("no AWS credentials found")
    SigV4Auth(credentials.get_frozen_credentials(), SIGNING_SERVICE, REGION).add_auth(request)
    return dict(request.headers)


def _call(method: str, url: str, agent_space_id: str, payload: dict | None = None,
          timeout: float = 130.0, as_operator: bool = False) -> dict:
    """Send one signed request and return the JSON body."""
    body = json.dumps(payload) if payload is not None else ""
    headers = _signed_headers(method, url, body, agent_space_id, as_operator)
    # The service asks clients to wait at least 120 seconds for a response.
    with httpx.Client(timeout=timeout) as client:
        response = client.request(method, url, content=body or None, headers=headers)
    if response.status_code >= 400:
        raise RuntimeError(f"{method} {url} -> {response.status_code}: {response.text[:800]}")
    return response.json() if response.content else {}


def fetch_agent_card(agent_space_id: str) -> dict:
    """Return the A2A agent card of DevOps Agent. Its `url` is the base for every call."""
    return _call("GET", f"{HOST}/.well-known/agent-card.json", agent_space_id)


# The card lists one interface per tenant. The tenant selects the skill: `chat` returns a
# completed answer, `investigation` returns a working task to poll. Without it the server
# guesses from keywords in the text, a fallback the docs call temporary.
CHAT = "chat"
INVESTIGATION = "investigation"


def _base_url(card: dict, tenant: str) -> str:
    """Return the URL of the card's interface for this tenant."""
    for interface in card.get("supportedInterfaces") or []:
        if interface.get("tenant") == tenant and interface.get("url"):
            return interface["url"].rstrip("/")
    return (card.get("url") or f"{HOST}/a2a").rstrip("/")


def send_message(
    agent_space_id: str,
    text: str,
    card: dict,
    tenant: str = INVESTIGATION,
    task_id: str | None = None,
    timeout: float = 130.0,
) -> dict:
    """Send one user message to a tenant. On `chat`, task_id is the thread to continue."""
    base = _base_url(card, tenant)
    payload = {
        "tenant": tenant,
        "message": {
            "role": "user",
            "parts": [{"kind": "text", "text": text}],
            "messageId": str(uuid.uuid4()),
        }
    }
    if task_id:
        payload["message"]["taskId"] = task_id
    return _call("POST", f"{base}/message:send", agent_space_id, payload, timeout,
                 as_operator=tenant == CHAT)


def get_task(agent_space_id: str, task_id: str, card: dict) -> dict:
    """Return the current state of one task. Only the investigation tenant has tasks."""
    base = _base_url(card, INVESTIGATION)
    return _call("GET", f"{base}/tasks/{task_id}?tenant={INVESTIGATION}", agent_space_id)


def _task_of(response: dict) -> dict:
    """Return the task inside a response.

    DevOps Agent wraps it in `task`, the HTTP+JSON binding. The JSON-RPC binding uses
    `result`. Either is accepted.
    """
    for key in ("task", "result"):
        value = response.get(key)
        if isinstance(value, dict):
            return value
    return response


def _state_of(result: dict) -> str:
    """Return the task state in lowercase A2A spelling.

    DevOps Agent returns the enum name, for example TASK_STATE_COMPLETED for completed.
    """
    state = (result.get("status") or {}).get("state") or "unknown"
    state = str(state)
    if state.upper().startswith("TASK_STATE_"):
        state = state[len("TASK_STATE_") :]
    return state.lower().replace("-", "_")


def _parts_text(parts: list | None) -> list[str]:
    """Return the text of each text part. DevOps Agent sends text parts with no `kind`."""
    return [
        part["text"]
        for part in (parts or [])
        if isinstance(part, dict) and part.get("text") and part.get("kind", "text") == "text"
    ]


def _text_of(result: dict) -> str:
    """Return the answer: the artifacts, else the status message, else the history."""
    chunks: list[str] = []
    for artifact in result.get("artifacts") or []:
        chunks += _parts_text(artifact.get("parts"))
    if not chunks:
        message = (result.get("status") or {}).get("message") or {}
        chunks += _parts_text(message.get("parts"))
    if not chunks:
        for message in result.get("history") or []:
            chunks += _parts_text(message.get("parts"))
    return "\n".join(chunks)


def delegate(agent_space_id: str, question: str, poll_seconds: int = 15, max_wait: int = 1200):
    """Send the question to the investigation tenant, then poll the task until it finishes.

    Every message to this tenant opens a new investigation. To talk with a finished one,
    use chat() and name its id. An investigation can take over ten minutes,
    hence the twenty-minute max_wait.
    """
    card = fetch_agent_card(agent_space_id)
    print(f"agent: {card.get('name', '(unnamed)')}")
    for skill in card.get("skills") or []:
        print(f"  skill: {skill.get('id') or skill.get('name')}")

    response = send_message(agent_space_id, question, card)
    result = _task_of(response)
    task_id = result.get("id") or result.get("taskId")
    state = _state_of(result)
    print(f"\ntask {task_id} -> {state}")

    waited = 0
    while state not in TERMINAL_STATES and waited < max_wait:
        time.sleep(poll_seconds)
        waited += poll_seconds
        result = _task_of(get_task(agent_space_id, task_id, card)) or result
        state = _state_of(result)
        print(f"  [{waited:>4}s] {state}")

    print(f"\n--- {state} ---\n{_text_of(result) or '(no text artifact returned)'}")
    return result


def chat(agent_space_id: str, text: str, thread_id: str | None = None) -> tuple[str, str]:
    """Send one message on the chat tenant and return (thread_id, answer).

    thread_id is the chat thread's id, returned by the first chat reply; the investigation's
    id is never sent here. Pass it back to continue the same thread, so DevOps Agent keeps
    what was said before. The reply comes back finished, in the same call; the chat tenant
    has no tasks/{id} to poll.
    """
    card = fetch_agent_card(agent_space_id)
    # A2A calls the chat thread a task, so the thread's id goes out as the task id.
    result = _task_of(send_message(agent_space_id, text, card, tenant=CHAT, task_id=thread_id,
                                   timeout=CHAT_TIMEOUT))
    thread_id = result.get("id") or result.get("taskId") or thread_id
    return thread_id, _text_of(result) or f"({_state_of(result)}, no text returned)"


def thread_record(agent_space_id: str, thread_id: str) -> tuple[bool, list[str]]:
    """Read a chat thread's journal: (has a title, the texts of the messages sent to it).

    The operator web app lists a chat only for the person who started it, and only once it
    has a title, so this is how to check that a thread will show there.
    """
    client = boto3.client("devops-agent", region_name=REGION)
    titled, sent, token = False, [], None
    while True:
        page = client.list_journal_records(agentSpaceId=agent_space_id, executionId=thread_id,
                                           limit=100, order="ASC", **({"nextToken": token} if token else {}))
        for record in page.get("records", []):
            titled |= record.get("recordType") == "chat_title"
            body = json.loads(record.get("content") or "{}")
            if record.get("recordType") == "message" and body.get("role") == "user":
                sent += [part["text"] for part in body.get("content", []) if part.get("text")]
        token = page.get("nextToken")
        if not token:
            return titled, sent


def main() -> int:
    agent_space_id = os.environ.get("AGENT_SPACE_ID")
    if not agent_space_id:
        print("AGENT_SPACE_ID is not set -- run `uv run deploy.py` first")
        return 1
    question = os.environ.get(
        "QUESTION", "Checkout customers are seeing errors. What is the cause and the fix?"
    )
    delegate(agent_space_id, question)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
