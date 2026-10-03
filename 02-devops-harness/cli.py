"""Chat with the DevOps harness that deploy.py put on AgentCore. Calls are SigV4-signed.

    uv run cli.py

Needs the DevOpsHarness stack. One run is one runtime session, so the orchestrator remembers
the conversation. Each graph step prints as "[orchestrator]" or "[security_review]", each tool
call as one line, for example "-> logs_recent_errors", and then "[decision] apply" and the answer.

    /state      models, tools, loop cycles and tokens held by the runtime
    exit        quit

Try: "Checkout customers are seeing errors in the last 30 minutes. What is the cause and the fix?"
"""

import json
import uuid

import boto3
from botocore.config import Config

STACK_NAME = "DevOpsHarness"  # the stack that deploy.py creates


def runtime_arn(session: boto3.Session) -> str:
    stack = session.client("cloudformation").describe_stacks(StackName=STACK_NAME)
    outputs = stack["Stacks"][0]["Outputs"]
    return next(o["OutputValue"] for o in outputs if o["OutputKey"] == "RuntimeArn")


def invoke(client, arn: str, session_id: str, payload: dict):
    """Send one payload and yield each streamed chunk: text, a tool call, or the state."""
    response = client.invoke_agent_runtime(
        agentRuntimeArn=arn,
        runtimeSessionId=session_id,  # AgentCore requires at least 33 characters
        payload=json.dumps(payload).encode(),
    )
    # iter_lines() reads 1024 bytes at a time by default, so the short step and tool lines
    # would wait in that buffer until the long final answer filled it. Read byte by byte.
    for line in response["response"].iter_lines(chunk_size=1):
        if line.startswith(b"data: "):
            yield json.loads(line[6:])


def print_state(state: dict) -> None:
    for role, model in state["models"].items():
        print(f"  {role:<16} {model}")
    print(f"  tools            {', '.join(state['tools'])}")
    print(f"  messages {len(state['messages'])}   loop cycles {state['cycles']}")
    print(f"  tokens   {state['tokens'].get('totalTokens', 0)} total")


def main() -> None:
    session = boto3.Session()
    # The stream is silent while a tool runs (the Opus review can take minutes), so the
    # default 60-second read timeout would cut the stream off mid-chunk.
    client = session.client("bedrock-agentcore", config=Config(read_timeout=900))
    arn = runtime_arn(session)
    session_id = str(uuid.uuid4())
    print(f"session {session_id}. Try /state, or exit.")

    while True:
        try:
            prompt = input("\n> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if prompt in ("exit", "quit"):
            break
        if prompt == "/state":
            print_state(next(invoke(client, arn, session_id, {"command": "state"})))
        elif prompt:
            for chunk in invoke(client, arn, session_id, {"prompt": prompt}):
                if isinstance(chunk, dict) and "node" in chunk:
                    print(f"\n[{chunk['node']}]", flush=True)
                elif isinstance(chunk, dict) and "tool" in chunk:
                    print(f"  -> {chunk['tool']}", flush=True)
                elif isinstance(chunk, dict) and "decision" in chunk:
                    print(f"\n[decision] {chunk['decision']}\n", flush=True)
                else:
                    print(chunk, flush=True)


if __name__ == "__main__":
    main()
