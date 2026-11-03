# 03 · Architecture

## MCP versus A2A

A2A runs both ways here. You hand the AWS DevOps Agent a whole task over A2A. During its investigation it calls an agent that you registered with it and associated with the Agent Space, for knowledge that it cannot get from AWS APIs, and its answer contains that knowledge. A2A itself has no call-back; DevOps Agent calls your specialist because `register.py` registered it.

Chapter 02 calls the DevOps Agent over MCP, and its orchestrator keeps the reasoning loop. This chapter hands the loop over.

| Direction | Protocol | What it is | Where |
|---|---|---|---|
| You to DevOps Agent | A2A | Task delegation (case 2). Your orchestrator hands over the question, and DevOps Agent owns the investigation | `orchestrator.py`, `a2a_delegate.py` |
| DevOps Agent to you | A2A | A remote agent (case 3). It delegates a sub-task to your specialist during the investigation | `specialist/agent.py`, `register.py` |
| You to DevOps Agent | MCP | A tool call (case 1). You keep the loop | chapter 02 |

MCP versus A2A is tool call versus task delegation, not local versus remote, and not short versus long: an MCP tool can start work that you poll, and an A2A agent can answer with a message at once. MCP hands over a tool call, and your loop decides the next step. A2A hands over a task with states, and the other agent decides how to do it, including whether to call the agents registered with it.

## What happens when you run the round trip

![One round trip, A2A both ways: orchestrator.py gets the DevOps Agent card and sends message:send with tenant investigation. AWS DevOps Agent owns the loop, reads your AWS account through the Agent Space role, and calls the registered specialist on AgentCore Runtime over A2A, signed as bedrock-agentcore. The specialist returns the owner, the freeze and the approver, and the task completes with the answer](images/roundtrip.png)

The same steps, with the requests and headers:

```
uv run cli.py
   |
   |  1. GET  connect.aidevops.{region}.api.aws/.well-known/agent-card.json
   |          SigV4 as `aidevops`,  X-Agent-Space-Id: <your space>
   |          -> the DevOps Agent's own card: skills `chat` and `investigate`
   |
   |  2. POST <interface url>/message:send     A2A-Version: 1.0
   |          tenant: "investigation"
   |          "Checkout customers are seeing 5xx in prod-us-east-1. What changed?"
   |          -> { task id, status.state: TASK_STATE_WORKING }
   v
AWS DevOps Agent   (now owns the loop)
   |
   |  reads alarms, deployments, topology through the role you gave it
   |  in stacks/agent_space.py
   |
   |  3. decides it needs to know how checkout-service is deployed
   |     -> looks at the remote agents associated with this Agent Space
   |     -> GETs OUR card, then calls us over A2A
   |        SigV4 as `bedrock-agentcore`, using the role from
   |        stacks/specialist.py
   v
Our specialist   (specialist/agent.py, on AgentCore Runtime)
   |
   |  get_deployment_topology("checkout-service"), get_change_policy(...)
   |  -> owner, promotion order, the change freeze and who must approve
   |
   '--> returns that to the DevOps Agent
        |
        |  4. the DevOps Agent folds our answer into its own reasoning and
        |     finishes the task
        v
   cli.py polls tasks/{id}?tenant=investigation until a terminal state,
   prints the artifact
```

Step 3 is the whole chapter. Everything else is setup.

## The two directions, side by side

The symmetry is the content, so the code keeps it visible:

| | You → DevOps Agent | DevOps Agent → you |
|---|---|---|
| File | `a2a_delegate.py` | `register.py` + `specialist/agent.py` |
| Registration needed | **None.** It serves a public regional endpoint | `register_service` + `associate_service` |
| Who signs | You, with your own credentials | The DevOps Agent, with a role you created |
| Signing service | `aidevops` | `bedrock-agentcore` |
| Card | `connect.aidevops.{region}.api.aws/.well-known/agent-card.json` | Read back via `bedrock-agentcore get-agent-card` |
| Auth options | SigV4, or a Bearer access token scoped to one Agent Space | SigV4 (`remoteagentsigv4`) or token (`remoteagent`) |

The asymmetry worth noticing: **outbound needs nothing.** You can delegate a task to the
DevOps Agent with credentials alone. Inbound is the direction that needs infrastructure,
because you are asking a managed service to reach into your account.

## Component by component

`specialist/agent.py` is a Strands agent on AgentCore Runtime. It answers what no AWS API knows: who owns a service and who is on call, the promotion order of its stages, whether a change freeze applies, which planned operations or security holds are in effect, the rollback rule, and the blast radius. It does not report what changed or what the metrics show, because DevOps Agent reads those from AWS and checks them.

The data is hard-coded, so every run gives the same answer. To use a real source, keep the tool signatures and replace `SERVICE_REGISTRY`, `CHANGE_FREEZES` and `ACTIVE_OPERATIONS` with readers for your service registry and change calendar.

No Docker. The specialist deploys as an AgentCore direct code deployment: `prebuild.py` installs Linux arm64 wheels into `build/specialist-code`, and CDK zips and uploads that directory. The zip limit is 250 MB, and 750 MB unzipped. `uv run deploy.py --local-build` builds `specialist/Dockerfile` instead, which needs Docker, for a dependency that a wheel-only zip cannot hold. Both give the same runtime, on port 9000, with the same agent card.

**`stacks/agent_space.py`** — the Agent Space and two roles. The roles are separate on
purpose: `agent_role` is what the agent may read during an investigation,
`operator_role` is what serves the web app. Both trust `aidevops.amazonaws.com`
conditioned on `aws:SourceAccount` and an `aws:SourceArn` of `…:agentspace/*`.

The Agent Space is a generic `CfnResource` rather than the typed L1. That is deliberate:
the typed `CfnAgentSpace` lags the API, so real code still reaches for
`add_property_override` for newer properties. Showing the raw CloudFormation is also
more honest on stage than showing a construct that hides it.

**`stacks/specialist.py`** — the runtime and the third role. `protocol_configuration="A2A"`
is the switch that makes the agent card exist. The invoke role's trust condition is
`…:service/*`, **not** `…:agentspace/*` — the Agent Space is not what is calling you, a
registered *service* is. Copying the wrong condition gives an `AccessDenied` with no
useful message, and it is the most common setup failure.

**`specialist/agent.py`** — a Strands `Agent` served by `serve_a2a` on :9000. The
agent's `name`, `description` and tool docstrings are written for a machine reader,
because they become the agent card, and the card is what the DevOps Agent routes on. If
the router does not pick your specialist, the fix is almost always a better skill
description, not more tools. The registration supplies only the name: DevOps Agent reads
the description from the card, and fetches the card again each session. To change the
description, edit the card and redeploy. Registering again creates a second service,
which DevOps Agent lists twice, and it calls the first match.

**`register.py`** — the two-step registration, plus a readable explanation when the
service rejects it. It reads the card URL back from the service instead of
constructing it.

**`a2a_delegate.py`** — SigV4 signing via `botocore.auth.SigV4Auth` rather than a
dependency, so you can see exactly what is signed. It takes the base URL of each tenant
from the card's `supportedInterfaces` rather than hardcoding it, for the same reason
`register.py` reads its card URL back: a URL you assembled yourself can disagree with the
one the service serves.

## After the investigation: the conversation

You chat with a finished investigation, like the web app's Chat with investigation button.
Over A2A, `orchestrator.py` goes on talking to DevOps Agent on the `chat` tenant: it names
the investigation by its id, and DevOps Agent reads the findings itself (in our run it called
`get_investigation` on that id). A new message to the `investigation` tenant would start a
second investigation, not continue the first. The first chat reply returns the chat thread's id, and every later
message sends that thread_id back, so the whole conversation stays on one thread. DevOps Agent never
returns `input-required`. When it asks a question or makes an offer, that comes back as a
normal reply, and the orchestrator answers it on the same thread.

## Why polling, not streaming

`investigate` is asynchronous and takes several minutes (5 to 12 in our runs).
`SubscribeToTask` exists, and is a better fit for a production integration;
`message:stream` serves only the `chat` tenant.
This chapter polls `tasks/{id}` because polling is the shape that makes the *task*
nature obvious — you handed work over and you are checking whether it is done. A stream
reads like a slow function call, which is the wrong mental model for A2A.

The client timeout is 130 seconds. The service asks for at least 120, because a first
response can take 5 to 30 seconds. Default MCP and HTTP client timeouts are well below
that and will cut the demo off mid-answer.

## The incident

The specialist's data is hard-coded, so its half of the round trip is deterministic. The
DevOps Agent's half needs something real to find, so `stacks/demo_workload.py` deploys
`checkout-service` broken on purpose: its target group health check asks for `/health`,
which the container answers with 404, and a listener rule sends `/checkout*` to a target
group with no targets, where the ALB answers 503 itself. Its docstring gives the three deploys in order.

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
