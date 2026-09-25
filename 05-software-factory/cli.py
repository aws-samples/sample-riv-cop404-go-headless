"""Drive the software factory from your terminal. One goal in, one release out.

    uv run cli.py "a POC url shortener with a REST API"
    uv run cli.py --goal-file goal.md --mcp ./mcp.json
    uv run cli.py --stage review --work-item sdlc-1a2b3c   one stage on existing work

The loop lives here, not in the runtime. A stage starts with one SigV4-signed call and then
this file polls until it finishes, because one AgentCore request must end inside 15 minutes
and a build stage often runs longer. Every call carries the same runtimeSessionId, so the
stages share one workspace in one microVM. After the reviewer approves, the factory stops
and asks you. Nothing is released until a person types yes, which is the human in the loop.

MCP servers come from a config file in the standard `mcpServers` shape. cli.py looks for
--mcp, then ./mcp.json, then ~/.agents/mcp.json, then ~/.agents/agents.json, and sends the
map in the payload so the runtime loads the same servers you use locally. A server whose
command is missing in the runtime is skipped, and the runtime log names it.
"""

import argparse
import json
import os
import sys
import time
import uuid
from pathlib import Path

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

import telemetry

STACK = "SoftwareFactory"  # the stack that deploy.py creates
MCP_PLACES = ["mcp.json", "~/.agents/mcp.json", "~/.agents/agents.json"]
ATTEMPTS = 3  # how many build, test, review rounds before the factory gives up
POLL_SECONDS = 5  # how often to ask the runtime what the running stage has said
STAGE_MINUTES = 90  # how long one stage may run before this side gives up on it
HEARTBEAT_SECONDS = 60  # how long a quiet stage may go before this side says it is alive

# One line per stage, printed when it starts, so a person watching knows what it is for.
STAGE_PURPOSE = {
    "plan": "the planner agent turns the goal into requirements.md and spec.md",
    "build": "the builder agent writes the code from the spec",
    "test": "the tester agent writes and runs the tests, then test-report.md",
    "review": "the reviewer agent grades the work and approves it or asks for changes",
    "release": "the release agent writes release.md after a person approves",
}


def elapsed(since: float) -> str:
    seconds = int(time.monotonic() - since)
    return f"{seconds // 60}m{seconds % 60:02d}s"


def mcp_servers(given: str | None) -> dict:
    """Return the mcpServers map from the named file, or from the first place found."""
    places = [given] if given else MCP_PLACES
    for place in places:
        path = Path(place).expanduser()
        if path.is_file():
            config = json.loads(path.read_text())
            servers = config.get("mcpServers", config)
            telemetry.log("mcp config", file=str(path), servers=len(servers))
            return servers
    telemetry.log("mcp config", file="none", servers=0)
    return {}


def runtime_arn(session: boto3.Session) -> str:
    if arn := os.environ.get("FACTORY_RUNTIME_ARN"):
        return arn
    stack = session.client("cloudformation").describe_stacks(StackName=STACK)
    outputs = stack["Stacks"][0]["Outputs"]
    return next(o["OutputValue"] for o in outputs if o["OutputKey"] == "RuntimeArn")


def client(session: boto3.Session):
    # Every call is short now, because a stage runs in the background and this side polls.
    # The generous read timeout is left in place for the one call that can still be slow,
    # which is a status poll that arrives while the runtime is busy starting a stage.
    return session.client("bedrock-agentcore", config=Config(read_timeout=900))


def invoke(agentcore, arn: str, work_item: str, payload: dict, quiet: bool = False):
    """Send one payload, print the streamed text, and return the final dict."""
    response = agentcore.invoke_agent_runtime(
        agentRuntimeArn=arn,
        runtimeSessionId=work_item,  # 33 characters or longer, shared by every stage
        payload=json.dumps(payload).encode(),
    )
    text, result = [], {}
    for line in response["response"].iter_lines():
        if not line.startswith(b"data: "):
            continue
        chunk = json.loads(line[6:])
        if isinstance(chunk, str):
            text.append(chunk)
            if not quiet:
                print(chunk, end="", flush=True)
        else:
            result = chunk
    if text and not quiet:
        print()
    result.setdefault("text", "".join(text))
    return result


class StageFailed(Exception):
    """A stage ended in an error. `transient` is true when trying again can succeed."""

    def __init__(self, message: str, transient: bool):
        super().__init__(message)
        self.transient = transient


# Errors that Bedrock returns for a passing fault on its side. The stage did nothing wrong,
# and the same stage started again usually runs to the end.
TRANSIENT = ("internalserverexception", "throttlingexception", "serviceunavailable",
             "modelstreamerrorexception", "try your request again", "too many requests")
STAGE_TRIES = 3  # how many times a stage starts before a transient error is final


def stage(agentcore, arn: str, work_item: str, name: str, task: str, servers: dict):
    """Run one stage to the end, starting it again after a transient Bedrock error.

    A new start keeps the workspace, because every file the stage wrote is still on the
    microVM disk, so the retried stage picks up the files and finishes the work.
    """
    for attempt in range(1, STAGE_TRIES + 1):
        try:
            return stage_once(agentcore, arn, work_item, name, task, servers)
        except StageFailed as failure:
            if not failure.transient or attempt == STAGE_TRIES:
                sys.exit(f"\nFAILED  {failure}")
            print(f"\n  !!! {name} hit a temporary Bedrock error. Starting it again, "
                  f"try {attempt + 1} of {STAGE_TRIES}. ({str(failure)[:160]})", flush=True)
            telemetry.log("stage retry", stage=name, attempt=attempt + 1, error=str(failure)[:200])
            time.sleep(15 * attempt)


def stage_once(agentcore, arn: str, work_item: str, name: str, task: str, servers: dict):
    """Start one stage, follow it to the end, and report what it produced.

    The runtime answers the starting call at once and runs the stage as a background task,
    because one request must finish inside 15 minutes and a build stage often needs longer.
    This function then polls, printing the text the stage has written since the last poll.
    """
    with telemetry.span(f"call.{name}", work_item=work_item):
        begun = time.monotonic()
        print(f"\n{'=' * 72}\n{time.strftime('%H:%M:%S')}  STAGE {name.upper()}: "
              f"{STAGE_PURPOSE.get(name, '')}\n{'=' * 72}", flush=True)
        started = invoke(
            agentcore,
            arn,
            work_item,
            {"stage": name, "work_item": work_item, "task": task, "mcp_servers": servers},
            quiet=True,
        )
        if started.get("type") == "error":
            sys.exit(f"runtime rejected the call: {started['message']}")

        result, offset, deadline = {}, 0, time.monotonic() + STAGE_MINUTES * 60
        failures = 0
        last_output, last_line = time.monotonic(), "starting"
        while time.monotonic() < deadline:
            time.sleep(POLL_SECONDS)
            try:
                status = invoke(
                    agentcore,
                    arn,
                    work_item,
                    {"command": "status", "work_item": work_item, "offset": offset},
                    quiet=True,
                )
            except (BotoCoreError, ClientError) as error:
                # One poll among hundreds can meet a throttle or a dropped connection. The
                # stage keeps running in the runtime, so ask again instead of giving up.
                failures += 1
                telemetry.log("status poll failed", stage=name, error=str(error)[:200])
                if failures >= 20:
                    sys.exit(f"\nthe {name} stage could not be polled: {error}")
                continue
            failures = 0
            if status.get("text"):
                print(status["text"], end="", flush=True)
                offset = status.get("offset", offset)
                last_output = time.monotonic()
                last_line = status["text"].strip().splitlines()[-1][:100] if status["text"].strip() else last_line
            elif time.monotonic() - last_output >= HEARTBEAT_SECONDS:
                # The agent is inside one long step, such as a test run. Say so, so the
                # terminal never looks frozen.
                print(f"\n  ... {name} still working, {elapsed(begun)} so far. "
                      f"Last step: {last_line}", flush=True)
                last_output = time.monotonic()
            if status.get("status") == "error":
                error = str(status.get("error"))
                raise StageFailed(f"the {name} stage stopped after {elapsed(begun)}: {error}",
                                  transient=any(t in error.lower() for t in TRANSIENT))
            if status.get("status") == "done":
                result = status.get("result") or {}
                print()
                break
        else:
            sys.exit(f"\nthe {name} stage ran longer than {STAGE_MINUTES} minutes")

        files = [item["path"] for item in result.get("artifacts", [])
                 if "__pycache__" not in item["path"]]
        print(f"\n{time.strftime('%H:%M:%S')}  DONE {name.upper()} in {elapsed(begun)}, "
              f"{result.get('cycles', 0)} agent steps, "
              f"{result.get('tokens', {}).get('totalTokens', 0):,} tokens. "
              f"Workspace files: {', '.join(files) or 'none'}", flush=True)

        telemetry.log(
            "stage done",
            stage=name,
            cycles=result.get("cycles", 0),
            tokens=result.get("tokens", {}).get("totalTokens", 0),
            files=len(result.get("artifacts", [])),
        )
        return result


def show_artifacts(result: dict) -> None:
    for item in result.get("artifacts", []):
        print(f"  {item['bytes']:>7} bytes  {item['path']}")


def read_artifact(agentcore, arn: str, work_item: str, name: str) -> str:
    got = invoke(agentcore, arn, work_item, {"command": "read", "work_item": work_item,
                                             "path": name}, quiet=True)
    return got.get("text", "")


def approved(text: str) -> bool:
    return "REVISION NEEDED" not in text.upper() and "APPROVED" in text.upper()


def run(goal: str, servers: dict, work_item: str, auto_yes: bool) -> int:
    """Run the whole cycle: plan, then build, test and review, then a human gate."""
    session = boto3.Session()
    agentcore = client(session)
    arn = runtime_arn(session)
    print(f"work item {work_item}\ngoal: {goal.strip()[:200]}")

    with telemetry.span("factory.run", work_item=work_item):
        stage(agentcore, arn, work_item, "plan",
              f"The product goal is below. Write requirements.md and spec.md.\n\n{goal}",
              servers)

        for attempt in range(1, ATTEMPTS + 1):
            stage(agentcore, arn, work_item, "build",
                  "Implement the specification, and address review.md if it exists.",
                  servers)
            stage(agentcore, arn, work_item, "test",
                  "Write the tests, run them, and write test-report.md.", servers)
            verdict = stage(agentcore, arn, work_item, "review",
                            "Grade the work and write review.md.", servers)
            if approved(verdict["text"]):
                print(f"\nreviewer approved on attempt {attempt}")
                telemetry.record_rounds(attempt, "approved")
                break
            print(f"\nreviewer asked for changes, attempt {attempt} of {ATTEMPTS}")
        else:
            print("\nthe reviewer never approved. Read review.md in the workspace.")
            telemetry.record_rounds(ATTEMPTS, "unapproved")
            telemetry.flush()
            return 1

        state = invoke(agentcore, arn, work_item, {"command": "state",
                                                   "work_item": work_item}, quiet=True)
        print("\nArtifacts in the session workspace")
        show_artifacts(state)

        # The human in the loop. The factory stops here and waits for a person.
        print("\nRead the review before you answer:")
        print(read_artifact(agentcore, arn, work_item, "review.md")[:2000])
        answer = "yes" if auto_yes else input("\nRelease this work item? [yes/no] ").strip()
        telemetry.log("human decision", work_item=work_item, answer=answer or "none")
        telemetry.record_decision(answer)
        if answer.lower() not in ("y", "yes"):
            print("Not released. The workspace keeps every file for the next attempt.")
            telemetry.flush()
            return 2

        release = stage(agentcore, arn, work_item, "release",
                        "A person approved this work item. Write release.md.", servers)
        print("\nReleased. Final artifacts")
        show_artifacts(release)
        telemetry.flush()
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the software factory.")
    parser.add_argument("goal", nargs="?", help="the product goal, in one sentence")
    parser.add_argument("--goal-file", help="a file holding a longer goal")
    parser.add_argument("--mcp", help="an mcpServers config file")
    parser.add_argument("--work-item", help="reuse an existing work item id")
    parser.add_argument("--stage", help="run only this stage on an existing work item")
    parser.add_argument("--yes", action="store_true", help="skip the human gate")
    args = parser.parse_args()

    telemetry.start("cli")
    servers = mcp_servers(args.mcp)
    work_item = args.work_item or f"sdlc-{uuid.uuid4()}"  # 33 characters or longer

    if args.stage:
        session = boto3.Session()
        stage(client(session), runtime_arn(session), work_item, args.stage,
              args.goal or "Continue this work item.", servers)
        return 0

    goal = Path(args.goal_file).read_text() if args.goal_file else args.goal
    if not goal:
        parser.error("give a goal, or a --goal-file, or a --stage")
    return run(goal, servers, work_item, args.yes)


if __name__ == "__main__":
    sys.exit(main())
