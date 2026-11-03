# 03 · DevOps Agent round trip

This chapter is cases 2 and 3 of the talk. Case 2, orchestrate the response: your incident orchestrator hands the AWS DevOps Agent the whole investigation over A2A. Case 3, add domain expertise: during its investigation DevOps Agent calls a specialist agent that you deployed and registered with it.

A2A runs both ways here. You hand the AWS DevOps Agent a whole task over A2A. During its investigation it calls an agent that you registered with it and associated with the Agent Space, for knowledge that it cannot get from AWS APIs, and its answer contains that knowledge. A2A itself has no call-back; DevOps Agent calls your specialist because `register.py` registered it.

Chapter 02 calls the DevOps Agent over MCP, and its orchestrator keeps the reasoning loop. This chapter hands the loop over.

| Direction | Protocol | What it is | Where |
|---|---|---|---|
| You to DevOps Agent | A2A | Task delegation (case 2). Your orchestrator hands over the question, and DevOps Agent owns the investigation | `orchestrator.py`, `a2a_delegate.py` |
| DevOps Agent to you | A2A | A remote agent (case 3). It delegates a sub-task to your specialist during the investigation | `specialist/agent.py`, `register.py` |
| You to DevOps Agent | MCP | A tool call (case 1). You keep the loop | chapter 02 |

MCP versus A2A is tool call versus task delegation, not local versus remote, and not short versus long: an MCP tool can start work that you poll, and an A2A agent can answer with a message at once. MCP hands over a tool call, and your loop decides the next step. A2A hands over a task with states, and the other agent decides how to do it, including whether to call the agents registered with it.

The chapter also creates the Agent Space, with the two IAM roles it needs, so an empty account can run this chapter and chapter 02. To create only the Agent Space, deploy the first stack: `npx aws-cdk deploy COP404-AgentSpace`.

## The specialist

`specialist/agent.py` is a Strands agent on AgentCore Runtime. It answers what no AWS API knows: who owns a service and who is on call, the promotion order of its stages, whether a change freeze applies, which planned operations or security holds are in effect, the rollback rule, and the blast radius. It does not report what changed or what the metrics show, because DevOps Agent reads those from AWS and checks them.

The data is hard-coded, so every run gives the same answer. To use a real source, keep the tool signatures and replace `SERVICE_REGISTRY`, `CHANGE_FREEZES` and `ACTIVE_OPERATIONS` with readers for your service registry and change calendar.

## Prerequisites

1. [uv](https://docs.astral.sh/uv/) and Node.js for `npx aws-cdk`, at the version in `.node-version`.
2. AWS credentials. The stacks deploy to `us-east-1`. To deploy to `us-west-2`, the other Region with both DevOps Agent and AgentCore, set `COP404_REGION`.
3. Amazon Bedrock access to `us.anthropic.claude-sonnet-5`.
4. A CDK bootstrap in that account and Region. Run `npx aws-cdk bootstrap` once.
5. To run `register.py`, permission to register a remote agent with AWS DevOps Agent and associate it with the Agent Space. The registration uses SigV4 with the role in `stacks/specialist.py`, which the DevOps Agent service principal can assume. See Known limits.

No Docker. The specialist deploys as an AgentCore direct code deployment: `prebuild.py` installs Linux arm64 wheels into `build/specialist-code`, and CDK zips and uploads that directory. The zip limit is 250 MB, and 750 MB unzipped. `uv run deploy.py --local-build` builds `specialist/Dockerfile` instead, which needs Docker, for a dependency that a wheel-only zip cannot hold. Both give the same runtime, on port 9000, with the same agent card.

## Run it

```bash
cd 03-devops-agent-roundtrip
uv sync
uv run deploy.py        # both stacks, then writes roundtrip.env
source roundtrip.env
uv run register.py      # register the specialist as a remote agent
uv run test.py          # four checks: space, runtime, card, registration
uv run orchestrator.py  # the round trip: your orchestrator, DevOps Agent, your specialist
npx aws-cdk destroy --all
```

Two flags for `orchestrator.py`:

- `--investigation <id>` skips turn 1 and starts at turn 2: the follow-ups on one chat thread, about an investigation that already finished.
- `--step` waits for Enter before each turn to DevOps Agent, at a terminal only; without one it does nothing.
- Chats in the operator web app: the web app lists a chat only for the person who started it, and it signs you in as the Agent Space's operator role. Deploy with `uv run deploy.py --chat-as <your role ARN>` and every chat the orchestrator starts is signed the same way, so it shows in your web app chat list when you open the web app with Launch with IAM. The flag lets that one role assume the operator role and writes `OPERATOR_ROLE_ARN` to `roundtrip.env`.
- `--thread <id>` sends the follow-ups on a chat you started in the operator web app (the id is in its URL, `/chat/<id>`). The web app lists only chats that you started there, so this is how the conversation shows up in it. The orchestrator stops if that chat has no title yet, and at the end checks that every turn is in it and prints the chat's web app link.

`uv run cli.py` sends the same question straight to DevOps Agent, with no orchestrator, as a fallback. `uv run cli.py --chat` uses the `chat` skill of the DevOps Agent instead, which answers at once. An investigation takes several minutes (5 to 12 in our runs).

To watch the hand-off, list the journal of the investigation with `aws devops-agent list-journal-records`. The call to the specialist is a `tool_use` block inside a `message` record that names `deployment_topology_agent`.

## Files, in reading order

```
specialist/agent.py       The specialist: Strands, served over A2A on port 9000
stacks/agent_space.py     COP404-AgentSpace: the Agent Space and its two roles
stacks/specialist.py      COP404-Specialist: the runtime and the role DevOps Agent assumes to call it
register.py               register_service and associate_service, for the specialist
orchestrator.py           Case 2: your incident orchestrator, one A2A tool
a2a_delegate.py           Hand the DevOps Agent a task over A2A and poll it
cli.py                    The same hand-off without an orchestrator, and --chat
test.py                   Check what deployed
app.py                    The CDK app; runs prebuild.py at synth time
deploy.py                 Deploy both stacks and write roundtrip.env
prebuild.py               Stage the arm64 package of the specialist
region.py                 The Region of the chapter
specialist/Dockerfile     The container build, for uv run deploy.py --local-build
stacks/demo_workload.py   COP404-DemoWorkload: checkout-service, broken on purpose, for DevOps Agent to investigate
```

[architecture.md](architecture.md) explains what happens during a round trip.

## Known limits

1. Registering a remote agent can be rejected, for example without permission to register and associate services, or when DevOps Agent cannot fetch the agent card with the invoke role. `register.py` prints the service's message. Without registration the runtime still deploys and serves its card, and `orchestrator.py` and `cli.py` still work.
2. The `tenant` field of `message:send` picks the skill: `investigation` or `chat`. Without it, the server guesses from keywords in the text, a fallback that the DevOps Agent docs call temporary, and a bare symptom can get a chat answer. `a2a_delegate.py` always sends `tenant`, and polls with `?tenant=investigation`.
3. `message:send` returns within seconds with the task `working`. In our runs the task stayed `working` until the investigation finished, 11 to 12 minutes, and then completed with the answer. The investigation also has its own id, executions and journal; if a task ever completes early, look for `[[investigation:<id>:<title>]]` in the answer and follow that id.
4. `register.py` is one-way. A second run registers a second service, which DevOps Agent then lists twice, and it calls the first match. Run it again only when the runtime ARN, the invoke role or the signing service changes, not when the code, the prompt or the tools change.
5. The registration supplies only the name. DevOps Agent reads the remote agent's description from its agent card, and fetches the card again each session, so to change the description, edit the card in `specialist/agent.py` and redeploy. Do not register again.
6. You chat with a finished investigation, like the web app's Chat with investigation button: follow-ups go to the `chat` tenant and name the investigation's id, and DevOps Agent reads its findings itself (in our run it called `get_investigation` on that id). A new message to the `investigation` tenant would start a second investigation, not continue the first. On the `chat` tenant, the first chat reply returns the chat thread's id, and `orchestrator.py` sends that `thread_id` back with each later message to stay on the same thread (A2A calls the thread a task, so it travels as the message's `taskId`). The investigation's id is never sent as the thread. DevOps Agent never returns `input-required`, so its questions come back as normal replies, and the orchestrator answers them on the same thread.

## Details that fail at runtime, not at synth

1. The signing service is the callee's. You sign as `aidevops` to call the DevOps Agent, and it signs as `bedrock-agentcore` to call your runtime.
2. Every request to the DevOps Agent needs `A2A-Version: 1.0`, or the server answers HTTP 400.
3. The DevOps Agent answers in the HTTP+JSON binding: a `task` envelope, states such as `TASK_STATE_COMPLETED`, and text parts with no `kind`. `a2a_delegate.py` reads both bindings. The specialist, through `serve_a2a`, serves the JSON-RPC binding.
4. Chat and backlog are separate IAM namespaces. Investigations also need `GetBacklogTask`, `ListBacklogTasks` and `ListJournalRecords`. Without them, `tasks/{id}:subscribe` answers 404 TASK_NOT_FOUND.
5. The Agent Space roles trust DevOps Agent on `…:agentspace/*`. The role that DevOps Agent assumes to call the specialist trusts it on `…:service/*`. Compare `stacks/agent_space.py` with `stacks/specialist.py`.
6. The operator role needs `sts:TagSession` as well as `sts:AssumeRole`, or the web app fails at sign-in.
7. `protocol_configuration="A2A"` on the runtime makes the agent card exist. Without it, `GetAgentCard` returns 400.
8. The card is at `/.well-known/agent-card.json`. `register.py` reads the URL back from the runtime, because a URL built by hand that differs from it gives 404 UnknownOperationException.
9. Registered names cannot contain spaces.
10. The entry point is argv-style and relative to the root of the zip: `["agent.py"]`.
11. The control plane takes `agentRuntimeId` and the data plane takes `agentRuntimeArn`. The ARN in `GetAgentRuntime` raises `ParamValidationError`, which is not a `ClientError`.
12. The execution role needs CloudWatch Logs permissions, or the runtime answers and writes no logs.
