# 05 · Software factory

This chapter turns one product goal into a released MVP. Five agents run in turn on Amazon Bedrock
AgentCore Runtime: plan, build, test, review, and release. Build, test, and review repeat until the
reviewer approves, three rounds at most. Then the factory stops and asks a person before it releases.
See [architecture.md](architecture.md) for the design.

Every call is signed with SigV4 from your own AWS credentials. The runtime has no Cognito and no
bearer token. Every stage sends an OpenTelemetry audit trail to CloudWatch by default.

## Prerequisites

You need these items:

1. [uv](https://docs.astral.sh/uv/) and Node.js for `npx aws-cdk`.
2. AWS credentials and a Region in your environment or `~/.aws`. The examples use `us-west-2`.
3. Amazon Bedrock access to Claude Sonnet 5 in that Region. `agent.py` and `deploy.py` name
   `us.anthropic.claude-sonnet-5`.
4. A CDK bootstrap in that account and Region. Run `npx aws-cdk bootstrap` once.

## How to run this chapter

```bash
cd 05-software-factory
uv sync                                    # once
uv run deploy.py                           # build the code zip and deploy the SoftwareFactory stack
uv run cli.py "a task tracker MVP with projects, tasks, workflow, assignment and a summary"
uv run test.py --yes                       # the full cycle on the built-in goal, then the checks
npx aws-cdk destroy                        # remove the stack
```

`deploy.py` is safe to run again. A change to `agent.py` or `telemetry.py` updates the same runtime
in place. A change to `cli.py` or `test.py` needs no deploy, because those files run on your laptop.

## Give the factory a goal

`cli.py` takes a short goal as an argument, or a longer goal from a file:

```bash
uv run cli.py "a URL shortener with a REST API"
uv run cli.py --goal-file goal.md
uv run cli.py --goal-file goal.md --yes    # approve the release without the prompt
```

After the reviewer approves, `cli.py` asks `Release this work item? [yes/no]`. Nothing is released
until you type yes. Use `--yes` only for an unattended run.

A full run takes about 15 to 30 minutes for a goal with five features. The terminal shows each step
as it runs:

```
10:58:14  STAGE BUILD: the builder agent writes the code from the spec
[shell] {"command": "timeout 300 python3 -m pytest -q"}
  ... build still working, 4m00s so far. Last step: [shell] ...
11:02:40  DONE BUILD in 4m26s, 22 agent steps, 822,059 tokens. Workspace files: ...
>>> ROUND 1 of 3: build, test, review
>>> REVIEWER APPROVED in round 1
```

The first lines print the work item id, for example `sdlc-4eef6708-...`. Keep it. You need it to
run one stage again or to read a file.

To run one stage again on an existing work item, name the stage and the work item:

```bash
uv run cli.py --stage review --work-item sdlc-4eef6708-6065-4c4d-872b-10a7e1d627e8
```

## Where the code goes

The agents write every file in the workspace of the work item, inside its AgentCore session. The
files are `requirements.md`, `spec.md`, the code, the tests, `test-report.md`, `review.md`, and
`release.md`. The workspace lives only as long as the session. When AgentCore ends an idle session,
the files go with it. Copy the files out before that.

To read one file, send the `read` command with the same work item id:

```python
import json, boto3
arn = "<RuntimeArn from the stack outputs>"
work_item = "sdlc-4eef6708-6065-4c4d-872b-10a7e1d627e8"
response = boto3.client("bedrock-agentcore", region_name="us-west-2").invoke_agent_runtime(
    agentRuntimeArn=arn, runtimeSessionId=work_item,
    payload=json.dumps({"command": "read", "work_item": work_item, "path": "release.md"}).encode())
print(response["response"].read().decode())
```

## How to prove it works

`uv run test.py --yes` runs the whole cycle and ends with a list of checks. A good run ends with
`PASS: the factory ran the full cycle for sdlc-...`. The checks confirm that each stage wrote its
files, that the reviewer approved within three rounds, that the release ran only after the approval,
and that the metrics reached CloudWatch.

To see the audit trail:

1. Open CloudWatch Query Studio and query the metrics `factory_stage_duration`,
   `factory_stage_tokens`, `factory_review_verdicts`, `factory_rounds`, and
   `factory_release_decisions`.
2. Open X-Ray traces for the service `software_factory.DEFAULT`.
3. Read the runtime log group `/aws/bedrock-agentcore/runtimes/<runtime id>-DEFAULT`. It has one
   line for each stage start, each tool call, and each stage end.

## Grade the agents with evals

`test.py` checks one product that the factory builds. `evals.py` checks the agents that build
it. Run the evals after every change to `agent.py`, for example to a stage's instructions, its
tools, or the model:

```bash
uv run evals.py                  # both suites, about two minutes
uv run evals.py --suite review   # one suite
```

The evals run the real stage agents on your laptop with your own AWS credentials, so you do not
deploy first. The reviewer suite checks that the reviewer rejects a stub and approves finished
work. The planner suite checks that the planner writes `requirements.md` and `spec.md` and no
code. Each suite must score 0.8 or more, and the command exits 1 when a suite scores less. Every
score also goes to CloudWatch as `factory_eval_score`. The docstring of `evals.py` explains the
scoring and how to add a case.

The workflow `.github/workflows/05-software-factory-evals.yml` runs the same command on every
pull request that changes `agent.py`, `evals.py`, `telemetry.py`, or the dependencies. It signs
in to AWS through a GitHub OIDC role, so GitHub stores no access key. Before the first run, do
these steps:

1. Create an IAM role that trusts the GitHub OIDC provider for this repository.
2. Give the role `bedrock:InvokeModel` and `bedrock:InvokeModelWithResponseStream` on the
   Claude Sonnet 5 inference profile, and `cloudwatch:PutMetricData`.
3. Set the role ARN as the repository variable `FACTORY_EVALS_ROLE_ARN`.

## Configuration

These environment variables change the defaults:

| Variable | Where | Default | Effect |
|---|---|---|---|
| `FACTORY_RUNTIME_ARN` | laptop | stack output | The runtime that `cli.py` calls |
| `FACTORY_STAGE_TIMEOUT_SECONDS` | runtime | `4800` | The time limit for one stage |
| `FACTORY_STAGE_IDLE_SECONDS` | runtime | `600` | A stage that sends nothing for this long fails |
| `FACTORY_METRICS` / `FACTORY_TRACES` | both | `on` | Set `off` to stop metrics or traces |
| `FACTORY_METRICS_SECONDS` | both | `15` | The export interval for metrics |

## Known limits

1. The runtime has no Node.js, so an MCP server that needs `npx` is skipped. The Playwright server in
   `mcp.json` is skipped for this reason, and the stages test an app with `curl` and pytest instead.
   For browser tests, use AgentCore Browser or a container runtime.
2. When Bedrock returns a temporary error, `cli.py` starts the stage again, up to three times. The
   files that the stage already wrote stay in place.
3. A stage can leave a test server running after it ends. The next stage can then reach the old
   server on the same port.
