"""Drive the software factory from your terminal. One goal in, working code out.

    uv run cli.py "a task tracker MVP with projects, tasks and a summary"
    uv run cli.py --goal-file goal.md --yes         answer every question with its default
    uv run cli.py --work-item sdlc-1a2b... --download   fetch the code of an earlier run
    uv run cli.py --stage review --work-item sdlc-1a2b...   one stage on existing work

The cycle, and the three places where it stops for you:

    clarify    the factory asks up to five questions, each with a default   <- you answer
    plan       it writes features.md, requirements.md and spec.md
               it shows features.md and waits                              <- yes, no, or changes
    build, test, review, three rounds at most
               it downloads the code to out/<work item>.zip and shows it
               it shows review.md and waits                                <- release, yes or no
    release    it writes release.md, and the download is refreshed

The loop lives here, not in the runtime. A stage starts with one SigV4-signed call and this
file polls until it ends, because one AgentCore request must end inside 15 minutes and a
build stage often runs longer. Every call carries the same runtimeSessionId, so the stages
share one workspace in one microVM. The code stays there until the session ends, which is
why the download matters.

MCP servers come from --mcp, then ./mcp.json, then ~/.agents/mcp.json, then
~/.agents/agents.json. A server whose command is missing in the runtime is skipped.
"""

import argparse
import base64
import json
import os
import sys
import time
import uuid
import zipfile
from pathlib import Path

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

import telemetry
import ui

STACK = "SoftwareFactory"  # the stack that deploy.py creates
MCP_PLACES = ["mcp.json", "~/.agents/mcp.json", "~/.agents/agents.json"]
ATTEMPTS = 3  # how many build, test, review rounds before the factory gives up
PLAN_ROUNDS = 3  # how many times a person may send the feature list back
POLL_SECONDS = 5  # how often to ask the runtime what the running stage has said
STAGE_MINUTES = 90  # how long one stage may run before this side gives up on it
HEARTBEAT_SECONDS = 60  # how long a quiet stage may go before this side says it is alive
OUT = Path("out")  # where downloads go, one zip and one folder per work item
YES = ("y", "yes")

# One line per stage, printed when it starts, so a person watching knows what it is for.
STAGE_PURPOSE = {
    "clarify": "the clarifier lists what the goal leaves open",
    "plan": "the planner writes features.md, requirements.md and spec.md",
    "build": "the builder writes the code from the spec",
    "test": "the tester writes and runs the tests, then test-report.md",
    "review": "the reviewer grades the work and approves it or asks for changes",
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
    # Every call is short, because a stage runs in the background and this side polls.
    # The generous read timeout covers a poll that arrives while the runtime starts a stage.
    return session.client("bedrock-agentcore", config=Config(read_timeout=900))


def invoke(agentcore, arn: str, work_item: str, payload: dict, quiet: bool = True) -> dict:
    """Send one payload and return the final dict. Streamed text lands in result["text"]."""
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
                ui.console.print(chunk, end="")
        else:
            result = chunk
    result.setdefault("text", "".join(text))
    return result


class StageFailed(Exception):
    """A stage ended in an error. `transient` is true when trying again can succeed."""

    def __init__(self, message: str, transient: bool):
        super().__init__(message)
        self.transient = transient


# Errors that Bedrock returns for a passing fault on its side. The same stage started again
# usually runs to the end.
TRANSIENT = ("internalserverexception", "throttlingexception", "serviceunavailable",
             "modelstreamerrorexception", "try your request again", "too many requests")
STAGE_TRIES = 3  # how many times a stage starts before a transient error is final


def stage(agentcore, arn: str, work_item: str, name: str, task: str, servers: dict,
          show: bool = True) -> dict:
    """Run one stage to the end, starting it again after a transient Bedrock error.

    A new start keeps the workspace, because every file the stage wrote is still on the
    microVM disk, so the retried stage picks up the files and finishes the work.
    """
    for attempt in range(1, STAGE_TRIES + 1):
        try:
            return stage_once(agentcore, arn, work_item, name, task, servers, show)
        except StageFailed as failure:
            if not failure.transient or attempt == STAGE_TRIES:
                ui.fail(str(failure))
                sys.exit(1)
            ui.warn(f"{name} hit a temporary Bedrock error. Starting it again, try "
                    f"{attempt + 1} of {STAGE_TRIES}. ({str(failure)[:160]})")
            telemetry.log("stage retry", stage=name, attempt=attempt + 1, error=str(failure)[:200])
            time.sleep(15 * attempt)
    return {}


def stage_once(agentcore, arn: str, work_item: str, name: str, task: str, servers: dict,
               show: bool = True) -> dict:
    """Start one stage, follow it to the end, and report what it produced.

    show=False keeps the streamed text off the terminal, for a stage whose reply is data.
    """
    with telemetry.span(f"call.{name}", work_item=work_item):
        begun = time.monotonic()
        ui.stage_start(name, STAGE_PURPOSE.get(name, ""))
        started = invoke(agentcore, arn, work_item,
                         {"stage": name, "work_item": work_item, "task": task,
                          "mcp_servers": servers})
        if started.get("type") == "error":
            ui.fail(f"runtime rejected the call: {started['message']}")
            sys.exit(1)

        stream, result, offset = ui.Stream(), {}, 0
        deadline = time.monotonic() + STAGE_MINUTES * 60
        failures, last_output = 0, time.monotonic()
        while time.monotonic() < deadline:
            time.sleep(POLL_SECONDS)
            try:
                status = invoke(agentcore, arn, work_item,
                                {"command": "status", "work_item": work_item, "offset": offset})
            except (BotoCoreError, ClientError) as error:
                # One poll among hundreds can meet a throttle or a dropped connection. The
                # stage keeps running in the runtime, so ask again instead of giving up.
                failures += 1
                telemetry.log("status poll failed", stage=name, error=str(error)[:200])
                if failures >= 20:
                    ui.fail(f"the {name} stage could not be polled: {error}")
                    sys.exit(1)
                continue
            failures = 0
            if status.get("text"):
                if show:
                    stream.feed(status["text"])
                offset = status.get("offset", offset)
                last_output = time.monotonic()
            elif time.monotonic() - last_output >= HEARTBEAT_SECONDS:
                # The agent is inside one long step, such as a test run.
                ui.heartbeat(name, elapsed(begun), stream.last)
                last_output = time.monotonic()
            if status.get("status") == "error":
                stream.flush()
                error = str(status.get("error"))
                raise StageFailed(f"the {name} stage stopped after {elapsed(begun)}: {error}",
                                  transient=any(t in error.lower() for t in TRANSIENT))
            if status.get("status") == "done":
                stream.flush()
                result = status.get("result") or {}
                break
        else:
            ui.fail(f"the {name} stage ran longer than {STAGE_MINUTES} minutes")
            sys.exit(1)

        files = [item["path"] for item in result.get("artifacts", [])
                 if "__pycache__" not in item["path"]]
        ui.stage_done(name, elapsed(begun), result.get("cycles", 0),
                      result.get("tokens", {}).get("totalTokens", 0), files)
        telemetry.log("stage done", stage=name, cycles=result.get("cycles", 0),
                      tokens=result.get("tokens", {}).get("totalTokens", 0), files=len(files))
        return result


def read_artifact(agentcore, arn: str, work_item: str, name: str) -> str:
    got = invoke(agentcore, arn, work_item,
                 {"command": "read", "work_item": work_item, "path": name})
    return got.get("text", "")


def approved(text: str) -> bool:
    return "REVISION NEEDED" not in text.upper() and "APPROVED" in text.upper()


def parse_questions(text: str) -> list[dict]:
    """Return the clarifier's questions: the last JSON array of questions in its reply.

    The reply also holds tool-call lines such as `[read] {...}` and may wrap the array in a
    code fence, so try every `[` and keep the last one that decodes to a list of questions.
    """
    decoder, found = json.JSONDecoder(), []
    for start, char in enumerate(text):
        if char != "[":
            continue
        try:
            value, _ = decoder.raw_decode(text, start)
        except json.JSONDecodeError:
            continue
        if isinstance(value, list) and value and all(isinstance(q, dict) for q in value):
            questions = [q for q in value if q.get("question")]
            if questions:
                found = questions
    return found[:5]


def clarify(agentcore, arn, work_item: str, goal: str, servers: dict, auto_yes: bool) -> str:
    """Ask the clarifier's questions, and return the goal with the answers appended."""
    ui.info("Reading your goal to find what it leaves open. The questions follow in a moment.")
    result = stage(agentcore, arn, work_item, "clarify",
                   f"The product goal is below. List the questions to ask.\n\n{goal}", servers,
                   show=False)  # the reply is JSON; the questions are printed below
    questions = parse_questions(result.get("text", ""))
    if not questions:
        ui.ok("the goal is clear enough, no questions")
        return goal
    ui.info("Answer each question, or press Enter to keep the default in brackets.")
    answers = []
    for number, item in enumerate(questions, 1):
        question, default = f"{number}. {item['question']}", str(item.get("default", ""))
        if auto_yes:
            ui.auto(question, default)
            answer = default
        else:
            answer = ui.ask(question, default)
        answers.append(f"- {item['question']}\n  Answer: {answer}")
    telemetry.log("clarified", work_item=work_item, questions=len(questions))
    return f"{goal}\n\nAnswers to the clarifying questions:\n" + "\n".join(answers)


def plan(agentcore, arn, work_item: str, goal: str, servers: dict, auto_yes: bool) -> bool:
    """Plan, show features.md, and loop on the changes a person asks for. True means build."""
    task = f"The product goal is below. Write features.md, requirements.md and spec.md.\n\n{goal}"
    for _ in range(PLAN_ROUNDS):
        stage(agentcore, arn, work_item, "plan", task, servers)
        ui.markdown("features.md, for your approval",
                    read_artifact(agentcore, arn, work_item, "features.md"), "magenta")
        question = "Build these features? Type yes, no, or the changes you want"
        if auto_yes:
            ui.auto(question, "yes")
            answer = "yes"
        else:
            answer = ui.ask_text(question)
        telemetry.log("features decision", work_item=work_item,
                      answer=answer if answer.lower() in YES + ("n", "no") else "changes")
        if answer.lower() in YES:
            return True
        if answer.lower() in ("n", "no"):
            return False
        task = (f"A person read features.md and asked for these changes:\n\n{answer}\n\n"
                f"Update features.md, requirements.md and spec.md to match. The goal:\n\n{goal}")
    ui.warn(f"the feature list was sent back {PLAN_ROUNDS} times, so the factory stops here")
    return False


def download(agentcore, arn: str, work_item: str, out: Path = OUT) -> Path | None:
    """Save the workspace as out/<work item>.zip, unzip it beside the zip, and return it."""
    got = invoke(agentcore, arn, work_item, {"command": "bundle", "work_item": work_item})
    if got.get("type") != "bundle":
        ui.fail(f"the download failed: {got.get('message', got.get('text', 'no reply'))}")
        return None
    out.mkdir(parents=True, exist_ok=True)
    zip_path = out / f"{work_item}.zip"
    zip_path.write_bytes(base64.b64decode(got["zip_base64"]))
    folder = out / work_item
    with zipfile.ZipFile(zip_path) as archive:
        archive.extractall(folder)  # extractall drops absolute paths and ".." parts
    ui.download(zip_path.resolve(), folder.resolve(), got.get("bytes", 0))
    telemetry.log("downloaded", work_item=work_item, bytes=got.get("bytes", 0))
    return zip_path


def build_rounds(agentcore, arn, work_item: str, servers: dict) -> tuple[dict, int]:
    """Run build, test and review until the reviewer approves. Return the verdict, rounds."""
    verdict = {}
    for attempt in range(1, ATTEMPTS + 1):
        ui.round_start(attempt, ATTEMPTS)
        stage(agentcore, arn, work_item, "build",
              "Implement the specification, and address review.md if it exists.", servers)
        stage(agentcore, arn, work_item, "test",
              "Write the tests, run them, and write test-report.md.", servers)
        verdict = stage(agentcore, arn, work_item, "review",
                        "Grade the work and write review.md.", servers)
        if approved(verdict.get("text", "")):
            ui.ok(f"the reviewer approved in round {attempt}")
            telemetry.record_rounds(attempt, "approved")
            return verdict, attempt
        ui.warn(f"the reviewer asked for changes in round {attempt} of {ATTEMPTS}")
    telemetry.record_rounds(ATTEMPTS, "unapproved")
    return verdict, ATTEMPTS


def release_gate(agentcore, arn, work_item: str, auto_yes: bool) -> str:
    """Show review.md and ask whether to release. Return the answer."""
    ui.markdown("review.md", read_artifact(agentcore, arn, work_item, "review.md")[:4000],
                "green")
    question = "Release this work item? [yes/no]"
    if auto_yes:
        ui.auto(question, "yes")
        answer = "yes"
    else:
        answer = ui.ask_text(question)
    telemetry.log("human decision", work_item=work_item, answer=answer or "none")
    telemetry.record_decision(answer)
    return answer


def run(goal: str, servers: dict, work_item: str, auto_yes: bool, out: Path) -> int:
    """Run the whole cycle, with the three stops for a person."""
    session = boto3.Session()
    agentcore = client(session)
    arn = runtime_arn(session)
    ui.banner(work_item, goal)

    with telemetry.span("factory.run", work_item=work_item):
        goal = clarify(agentcore, arn, work_item, goal, servers, auto_yes)
        if not plan(agentcore, arn, work_item, goal, servers, auto_yes):
            ui.info("Not built. The plan stays in the workspace for this work item.")
            telemetry.flush()
            return 2

        verdict, _ = build_rounds(agentcore, arn, work_item, servers)
        folder = download(agentcore, arn, work_item, out)
        if folder:
            ui.code(out / work_item)
        if not approved(verdict.get("text", "")):
            ui.fail("the reviewer never approved. Read review.md in the download.")
            telemetry.flush()
            return 1

        if release_gate(agentcore, arn, work_item, auto_yes).lower() not in YES:
            ui.info("Not released. The code is still in the download and the workspace.")
            telemetry.flush()
            return 2
        release = stage(agentcore, arn, work_item, "release",
                        "A person approved this work item. Write release.md.", servers)
        ui.artifacts(release.get("artifacts", []), "released files")
        download(agentcore, arn, work_item, out)  # again, so the zip holds release.md
        ui.ok(f"released {work_item}")
        telemetry.flush()
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the software factory.")
    parser.add_argument("goal", nargs="?", help="the product goal, in one sentence")
    parser.add_argument("--goal-file", help="a file holding a longer goal")
    parser.add_argument("--mcp", help="an mcpServers config file")
    parser.add_argument("--work-item", help="reuse an existing work item id")
    parser.add_argument("--stage", help="run only this stage on an existing work item")
    parser.add_argument("--download", action="store_true",
                        help="download the code of --work-item and show it")
    parser.add_argument("--out", default=str(OUT), help="the download folder (default: out)")
    parser.add_argument("--yes", action="store_true",
                        help="take every default and approve every gate")
    args = parser.parse_args()

    telemetry.start("cli")
    out = Path(args.out)
    servers = mcp_servers(args.mcp)
    work_item = args.work_item or f"sdlc-{uuid.uuid4()}"  # 33 characters or longer

    if args.download or args.stage:
        if not args.work_item:
            parser.error("--download and --stage need --work-item")
        session = boto3.Session()
        agentcore, arn = client(session), runtime_arn(session)
        if args.stage:
            stage(agentcore, arn, work_item, args.stage,
                  args.goal or "Continue this work item.", servers)
        if args.download and download(agentcore, arn, work_item, out):
            ui.code(out / work_item)
        telemetry.flush()
        return 0

    goal = Path(args.goal_file).read_text() if args.goal_file else args.goal
    if not goal:
        parser.error("give a goal, or a --goal-file, or --work-item with --stage or --download")
    return run(goal, servers, work_item, args.yes, out)


if __name__ == "__main__":
    sys.exit(main())
