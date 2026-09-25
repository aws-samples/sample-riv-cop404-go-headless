# A minimal agent factory: Strands harness on AgentCore Runtime

*Reference architecture. Built from the official Strands and Amazon Bedrock AgentCore documentation. Current as of 24 September 2026.*

## What Strands harness is

Strands harness is a thin composition layer over the Strands Harness SDK. The SDK holds the model loop, tools, context management, sessions, memory, and hooks. The harness assembles those pieces into one agent with tested defaults and a tuned system prompt. The factory, `create_harness()` in Python or `createHarness()` in TypeScript, works in three steps. It resolves your options into SDK objects, such as a `Model` from a `provider/name` string, a memory manager, and intervention handlers. It assembles the built-in tools, plugins, subagents, and behaviors. It then constructs a plain `Agent`, and nothing wraps that agent afterward ([Compose with the Strands Harness SDK](https://strandsagents.com/docs/user-guide/harness/composing-with-sdk/)).

![What Strands harness is: resolve, assemble, construct](images/strands-harness.svg)

Every factory option is optional ([configuration reference](https://strandsagents.com/docs/user-guide/harness/reference/configuration/)). The default model is `bedrock/global.anthropic.claude-opus-4-8` with reasoning on. Prompt caching and context management are on, and sessions, long-term memory, and Agent Skills live under `./.agent/`. [AWS reports](https://strandsagents.com/blog/introducing-strands-harness/) that the context defaults drove most of a 28% lower token cost than other harnesses on the same models.

## The seams you build on

Three seams let you change the agent and keep the harness. First, any argument that the factory does not name passes straight to the `Agent` constructor, and your explicit value wins over the default. That is how `name`, `sandbox`, or `system_prompt` reach the agent. Second, the returned agent is yours to change after construction, including `agent.system_prompt` and the tools. Third, the harness exports what it composes: `HARNESS_CONTRACT`, `build_system_prompt`, and in Python `resolve_memory` and `resolve_interventions`. An agent built from raw SDK blocks can still use the tuned prompt through `build_system_prompt`.

Use the raw SDK when the agent has a shape that the harness does not assume. Examples are a tool set with no shell, a custom agent loop, and an orchestration of many agents. Because the harness returns a plain `Agent`, you move only that part to the SDK and keep the rest.

## What the factory is

The factory is two libraries and one seam. `create_harness()` from the `strands-harness` package returns a plain Strands `Agent`. That agent already has a shell, file tools, web access, long-term memory, and context management configured. Every argument to the factory is optional ([configuration reference](https://strandsagents.com/docs/user-guide/harness/reference/configuration/)). `BedrockAgentCoreApp` from the `bedrock-agentcore` package turns a plain Python function into the HTTP service that Amazon Bedrock AgentCore Runtime expects. The seam between them is about ten lines of code. That is the whole of what you write to move a local agent into a hosted one.

AgentCore Runtime is a serverless host for agents. It gives each session a dedicated microVM, which is a small virtual machine with its own CPU, memory, and filesystem. The microVM is terminated when the session ends ([deploy to AgentCore Runtime](https://strandsagents.com/docs/user-guide/sdk/deploy/deploy_to_bedrock_agentcore/)). That microVM is the reason the deployed agent needs no sandbox of its own. A harness agent running on your laptop needs a Docker container to keep its shell away from your files. A harness agent on AgentCore Runtime is already inside one.

The container contract is short. Build for ARM64, listen on port 8080, answer `POST /invocations`, and answer `GET /ping` for health checks. `BedrockAgentCoreApp` gives you the server and both endpoints, and the deploy command builds for ARM64, so the contract costs you nothing to meet.

## How this chapter runs

The figure shows the factory as this chapter builds it. `cli.py` on your laptop starts one stage at a time with a SigV4-signed call, then polls until that stage ends. `agent.py` on AgentCore Runtime runs each stage as its own harness agent in one microVM, so all stages share one workspace. The reviewer sends the work back to the builder until it approves, three rounds at most. Nothing is released until a person answers yes. Every stage sends metrics, traces, and log lines to CloudWatch.

![The software factory from goal to release](images/factory-flow.svg)

## SigV4 is the whole authentication story

AgentCore Runtime accepts either IAM SigV4, the AWS request signing scheme, or a JWT bearer token from an identity provider. One runtime uses one method at a time, and you create separate versions if you need both. AWS recommends SigV4 for service-to-service calls inside AWS. It recommends the JWT path when end users authenticate directly through an identity provider ([security best practices for AgentCore Runtime](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-security-best-practices.html)).

For a pipeline that you drive yourself, SigV4 is both the correct choice and the smaller one. Boto3 signs `invoke_agent_runtime` from the standard AWS credential chain, so `aws sso login` on your laptop is the entire client setup. There is no user pool to create, no token issuer to register, and no client secret to store. The same credential chain also covers the model, because the harness calls Amazon Bedrock with SigV4 as well ([harness quickstart](https://strandsagents.com/docs/user-guide/harness/quickstart/)).

Two identities take part in every invocation, and confusing them is the usual mistake.

| Identity | Signs | Needs permission for |
| --- | --- | --- |
| Your own credentials, from the local CLI | The call into the runtime | `bedrock-agentcore:InvokeAgentRuntime` on the runtime and on the endpoint |
| The runtime execution role, inside the microVM | Every AWS call the agent itself makes | `bedrock:InvokeModel`, the secret that holds the git token, CloudWatch Logs |

AWS authorizes the invoke against both the agent runtime and the agent endpoint. A request is denied if either one fails, so the caller policy must name both ARNs ([resource-based policies](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/resource-based-policies.html)).

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "InvokeTheFactory",
      "Effect": "Allow",
      "Action": "bedrock-agentcore:InvokeAgentRuntime",
      "Resource": [
        "arn:aws:bedrock-agentcore:us-west-2:111122223333:runtime/sdlc-*",
        "arn:aws:bedrock-agentcore:us-west-2:111122223333:runtime/sdlc-*/endpoint/*"
      ]
    },
    {
      "Sid": "NoUserIdDelegation",
      "Effect": "Deny",
      "Action": "bedrock-agentcore:InvokeAgentRuntimeForUser",
      "Resource": "*"
    }
  ]
}
```

The deny statement matters. `InvokeAgentRuntimeForUser` lets the caller assert a user identity as an opaque string. No identity provider inspects that string, so deny the action on every runtime that does not need it.

One property of the execution role decides how you scope it. Any code inside the microVM can read the execution role credentials from the instance metadata endpoint, which means the agent's own shell can read them. The microVM separates one session from another. It does not separate the agent from the role the agent runs as. Grant the role only what that stage of the pipeline needs. Keep the principals who can invoke the runtime at least as privileged as the role itself.

## One runtime, one session, one shared workspace

The stages of a software delivery pipeline pass files to each other. The planner writes a specification, the implementer edits a checkout, and the reviewer reads the difference between them. So the first design question is where those files live, because the microVM disappears at the end of the session.

Session storage answers it, and it is in preview today. Add one file system configuration to the runtime, and AgentCore mounts per-session storage at a path you choose. The storage is isolated per session, survives a stop and resume, needs no VPC, and needs no extra IAM permission ([file system configurations](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-filesystem-configurations.html)). Because the storage follows the session, three invocations that reuse one `runtimeSessionId` see one `/mnt/workspace`. The session id must be 33 characters or longer, so a UUID with a prefix works.

That gives the minimal shape: one container image, one runtime, one session per work item, and the stage named in the request payload. The alternative is one runtime per stage, which buys a separate execution role for each. It costs you the shared workspace, because session storage does not cross runtimes. A file system shared across runtimes means Amazon EFS or Amazon S3 Files, and both of those require a VPC. Start with one runtime and let the harness narrow each stage through its tool list. Split into separate runtimes when a stage needs AWS permissions that you refuse to give the others.

![The software factory pipeline](images/factory-pipeline.svg)

## The pipeline in three files

The first file defines the stages. Each one is a `create_harness()` call that narrows the defaults to its job. The planner gets no shell, because a planner that can run commands will write code. The implementer does the clone, and the reviewer inherits the checkout through the shared workspace. The reviewer gets `read` and `shell` but no `write` or `edit`. It can run the tests and read the diff, and it cannot repair what it is grading. The implementer keeps every built-in tool. It also gets a harness session keyed to the work item, so a second attempt after a review remembers the first.

```python
# agents.py
import os
from strands_harness import create_harness

WORKSPACE = os.environ.get("WORKSPACE", "/mnt/workspace")
WEB = ["web_fetch", "web_search"]

def planner(work_item):
    return create_harness(
        name="planner", memory=False, builtin_tools=["read", "write"] + WEB,
        instructions=f"Turn the issue in the task into {WORKSPACE}/spec.md, with "
                     f"acceptance tests. Write no code and clone nothing.")

def implementer(work_item):
    return create_harness(
        name="implementer",
        session={"id": work_item, "dir": f"{WORKSPACE}/.agent/sessions"},
        instructions=f"Clone the repo into {WORKSPACE}/repo if it is not there yet. "
                     f"Implement {WORKSPACE}/spec.md one task at a time and run the tests. "
                     f"Read {WORKSPACE}/review.md first if it exists.")

def reviewer(work_item):
    return create_harness(
        name="reviewer", memory=False, builtin_tools=["read", "shell"],
        instructions=f"Grade the diff in {WORKSPACE}/repo against {WORKSPACE}/spec.md. "
                     f"Write your reasons to {WORKSPACE}/review.md. Reply with the single "
                     f"word APPROVED, or with REVISION NEEDED.")

STAGES = {"plan": planner, "implement": implementer, "review": reviewer}
```

The default session directory is `./.agent/sessions`, which is inside the container image rather than inside the mount, so the implementer points it at `/mnt/workspace`. Anything the agent must keep between calls belongs under the mount path.

The second file is the seam. It reads the stage name from the payload, builds that agent, and runs it. Validate the payload before you use it, because a string default does not reject a caller who sends a list of content blocks.

```python
# app.py
from bedrock_agentcore.runtime import BedrockAgentCoreApp
from agents import STAGES

app = BedrockAgentCoreApp()

@app.entrypoint
def invoke(payload):
    stage, task = payload.get("stage"), payload.get("task")
    if stage not in STAGES or not isinstance(task, str) or not task.strip():
        return {"error": "payload needs a known stage and a non-empty string task"}
    agent = STAGES[stage](payload["work_item"])
    return {"stage": stage, "text": str(agent(task))}

if __name__ == "__main__":
    app.run()
```

The third file is the pipeline, and it runs on your laptop. It holds the only loop in the design.

```python
# pipeline.py
import json, sys, uuid, boto3

RUNTIME_ARN, ISSUE = sys.argv[1], open("issue.md").read()
client = boto3.client("bedrock-agentcore")
work_item = f"sdlc-{uuid.uuid4()}"          # 33 characters or longer

def call(stage, task):
    response = client.invoke_agent_runtime(
        agentRuntimeArn=RUNTIME_ARN, runtimeSessionId=work_item, qualifier="DEFAULT",
        payload=json.dumps({"stage": stage, "work_item": work_item, "task": task}).encode())
    return json.loads(response["response"].read())["text"]

call("plan", f"Write the specification for this issue.\n\n{ISSUE}")
for attempt in range(1, 4):
    call("implement", "Implement the specification and address any review notes.")
    if "REVISION NEEDED" not in call("review", "Grade the diff.").upper():
        print(f"approved on attempt {attempt}")
        break
else:
    sys.exit("three attempts produced no approval, read review.md in the session")
```

## Why the loop is a for statement

The Strands SDK ships `GraphBuilder`, and a local pipeline is a good fit for it, because a graph runs each node after its dependencies and passes each node's output to the nodes that depend on it. That fit disappears here. Every node is now a signed network call, and the nodes share their state through a mounted filesystem rather than through the graph. A graph engine adds a second place where control flow lives and buys nothing that `for attempt in range(1, 4)` does not already give you. The bound on the review loop is the range. The bound on any single stage is the runtime timeout.

You can still put a whole graph inside one runtime and invoke it once. That trades away per-stage retry, per-stage logs, and the option of a different execution role later, in exchange for one network call instead of three. Take that trade when the stages are short and always run together.

## Where a person approves the change

The harness gates risky tool calls through `interventions`, which pauses the agent and asks for approval. In a headless runtime there is nobody on the other side of that question. The gate never resolves, and the invocation waits until it times out. The approval boundary has to move somewhere a person actually is.

Put it on the pull request. Give the execution role read access to a secret that holds a git token, and let that token push a branch but not merge one. Then set a branch protection rule that requires a human review. The reviewer stage then grades the work and the driver bounds the attempts, while the merge stays a human act. This is a stronger boundary than a prompt, because it does not depend on the agent respecting anything.

## Deploy it and invoke it

The AgentCore CLI builds the ARM64 image, pushes it to Amazon ECR, and creates the runtime. It replaces the older `bedrock-agentcore-starter-toolkit`, so uninstall that first if you have it.

```bash
pip install strands-harness bedrock-agentcore
npm install -g @aws/agentcore
agentcore deploy
```

Test the seam before you deploy anything, because the failure modes of your payload handling are much cheaper to find locally. `python app.py` serves the same two endpoints on port 8080. The `WORKSPACE` variable moves the mount path to a directory that exists on your machine.

```bash
WORKSPACE=./work python app.py
curl -X POST http://localhost:8080/invocations -H 'Content-Type: application/json' \
  -d '{"stage": "review", "work_item": "local-test", "task": "Grade the diff."}'
```

The CLI does not configure the mount. Create the runtime through boto3 when you want session storage, or add the same `filesystemConfigurations` key to an `update_agent_runtime` call afterwards.

```python
import boto3
boto3.client("bedrock-agentcore-control").create_agent_runtime(
    agentRuntimeName="sdlc-factory",
    agentRuntimeArtifact={"containerConfiguration": {
        "containerUri": "111122223333.dkr.ecr.us-west-2.amazonaws.com/sdlc-factory:latest"}},
    networkConfiguration={"networkMode": "PUBLIC"},
    filesystemConfigurations=[{"sessionStorage": {"mountPath": "/mnt/workspace"}}],
    roleArn="arn:aws:iam::111122223333:role/SdlcFactoryExecutionRole")
```

Then run the pipeline against the ARN the call returns.

```bash
python pipeline.py arn:aws:bedrock-agentcore:us-west-2:111122223333:runtime/sdlc-factory-a1b2c3
```

## Gate changes to the agents

The pipeline checks each change to the code. Strands Evals checks changes to the agents themselves, such as a new instruction block, a narrower tool list, or a model upgrade. The `strands-evals` command installs with `strands-agents-evals`. In continuous integration, `validate` fails on schema errors before any model call, and `run` fails the build through a `--fail-on` rule ([Evals CLI](https://strandsagents.com/docs/user-guide/evals-sdk/cli/)). Add every production failure to the suite as a new case, so that the suite grows out of real defects rather than imagined ones.

```bash
strands-evals validate experiments/sdlc.json
strands-evals run experiments/sdlc.json --agent agents:implementer \
  --fail-on threshold:0.85 -o sdlc-report.json
```
