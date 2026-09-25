"""Run one product idea through the whole factory and check what came out.

    uv run test.py                 # the built-in goal, with the human gate
    uv run test.py --yes           # approve the release without asking
    uv run test.py --goal "..."    # your own goal

The test gives the factory a small product idea, then lets the stages run: plan, then
build, test and review until the reviewer approves, then the human gate, then release. It
prints the deployed resources and every artifact, and it fails unless the factory produced
the files each stage owns, the reviewer approved, and the release step ran after a person
said yes.
"""

import argparse
import sys
import uuid

import boto3

import telemetry
from cli import (
    ATTEMPTS,
    STACK,
    approved,
    client,
    invoke,
    mcp_servers,
    read_artifact,
    runtime_arn,
    show_artifacts,
    stage,
)

GOAL = """\
Build TaskFlow, the MVP of a small team task tracker, as a single Python file named
taskflow.py that uses only the Python standard library (http.server, json, sqlite3 or
in-memory storage). It serves a JSON HTTP API on port 8000 and has five features:

1. Projects: POST /projects {"name": "..."} creates a project; GET /projects lists them.
2. Tasks: POST /projects/<id>/tasks {"title": "...", "priority": "low|medium|high"}
   creates a task with status "todo"; GET /projects/<id>/tasks lists them, and accepts
   ?status= and ?priority= filters.
3. Workflow: PATCH /tasks/<id> {"status": "..."} moves a task along todo -> doing -> done
   only. Any other transition returns 409 with an error message.
4. Assignment: PATCH /tasks/<id> {"assignee": "..."} sets the owner; GET /users/<name>/tasks
   lists the open tasks of that person.
5. Summary: GET /projects/<id>/summary returns the task counts per status and the percent
   done.

Invalid JSON or a missing field returns 400, an unknown id returns 404, and an unsupported
method returns 405. Every response is JSON. Keep the program under 400 lines, and ship
pytest tests that start the server on a free port in the background and exercise every
feature."""


def resources(session: boto3.Session) -> None:
    """Print every resource in the stack, as CloudFormation reports it."""
    found = session.client("cloudformation").describe_stack_resources(StackName=STACK)
    print(f"Deployed resources\n  stack     {STACK} in {session.region_name}")
    for r in found["StackResources"]:
        kind = r["ResourceType"].replace("AWS::", "")
        print(f"  {kind:<26} {r['PhysicalResourceId'].split('/')[-1]}  {r['ResourceStatus']}")


def runtime_state(session: boto3.Session, arn: str) -> dict:
    control = session.client("bedrock-agentcore-control")
    got = control.get_agent_runtime(agentRuntimeId=arn.split("/")[-1])
    return {"status": got["status"], "version": got["agentRuntimeVersion"]}


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the factory end to end.")
    parser.add_argument("--goal", default=GOAL)
    parser.add_argument("--mcp")
    parser.add_argument("--yes", action="store_true", help="skip the human gate")
    args = parser.parse_args()

    telemetry.start("test")
    session = boto3.Session()
    agentcore = client(session)
    arn = runtime_arn(session)
    servers = mcp_servers(args.mcp)
    work_item = f"sdlc-{uuid.uuid4()}"

    resources(session)
    deployed = runtime_state(session, arn)
    print(f"  runtime   {deployed['status']}, version {deployed['version']}")
    print(f"  mcp       {len(servers)} servers from the config")
    print(f"\nwork item {work_item}")

    with telemetry.span("test.run", work_item=work_item):
        plan = stage(agentcore, arn, work_item, "plan",
                     f"The product goal is below. Write requirements.md and spec.md.\n\n"
                     f"{args.goal}", servers)

        verdict, rounds = {}, 0
        for rounds in range(1, ATTEMPTS + 1):
            print(f"\n>>> ROUND {rounds} of {ATTEMPTS}: build, test, review", flush=True)
            stage(agentcore, arn, work_item, "build",
                  "Implement the specification, and address review.md if it exists.",
                  servers)
            stage(agentcore, arn, work_item, "test",
                  "Write the tests, run them, and write test-report.md.", servers)
            verdict = stage(agentcore, arn, work_item, "review",
                            "Grade the work and write review.md.", servers)
            if approved(verdict["text"]):
                print(f"\n>>> REVIEWER APPROVED in round {rounds}", flush=True)
                break
            print(f"\n>>> REVIEWER ASKED FOR CHANGES in round {rounds}", flush=True)
        telemetry.record_rounds(rounds, "approved" if approved(verdict.get("text", "")) else "unapproved")

        state = invoke(agentcore, arn, work_item,
                       {"command": "state", "work_item": work_item}, quiet=True)
        files = {item["path"] for item in state.get("artifacts", [])}
        print("\nArtifacts in the session workspace")
        show_artifacts(state)

        print("\nReview")
        print(read_artifact(agentcore, arn, work_item, "review.md")[:1200])

        # The human in the loop. Nothing is released until a person answers.
        answer = "yes" if args.yes else input("\nRelease this work item? [yes/no] ").strip()
        telemetry.log("human decision", work_item=work_item, answer=answer or "none")
        telemetry.record_decision(answer)
        released = {}
        if answer.lower() in ("y", "yes"):
            released = stage(agentcore, arn, work_item, "release",
                             "A person approved this work item. Write release.md.", servers)
            files |= {item["path"] for item in released.get("artifacts", [])}

    code_files = [f for f in files if f.endswith((".py", ".js", ".ts")) and "test" not in f]
    sent = telemetry.flush()
    checks = {
        "the planner wrote the requirements": "requirements.md" in files,
        "the planner wrote the specification": "spec.md" in files,
        "the builder wrote code": bool(code_files),
        "the tester wrote a test report": "test-report.md" in files,
        "the reviewer wrote a review": "review.md" in files,
        "the reviewer approved": approved(verdict.get("text", "")),
        "the reviewer needed no more than the allowed rounds": rounds <= ATTEMPTS,
        "the release ran only after a person said yes": bool(released) == (
            answer.lower() in ("y", "yes")
        ),
        "the release notes exist when released": (not released) or "release.md" in files,
        "the metrics reached the CloudWatch endpoint": sent,
    }
    print("\nChecks")
    for claim, passed in checks.items():
        print(f"  {'pass' if passed else 'FAIL'}  {claim}")
    print(f"\nrounds of build, test and review: {rounds}")
    print(f"stages of the cycle: plan, build, test, review"
          f"{', release' if released else ' (release withheld)'}")
    print("metrics: factory_stage_duration, factory_stage_tokens, factory_review_verdicts,"
          " factory_rounds and factory_release_decisions, in CloudWatch Query Studio")

    if not all(checks.values()):
        return 1
    print(f"\nPASS: the factory ran the full cycle for {work_item}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
