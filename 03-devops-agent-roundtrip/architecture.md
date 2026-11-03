# 03 · Architecture

## What happens when you run the round trip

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
which the container answers with 404. Its docstring gives the three deploys in order.
