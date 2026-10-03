# A DevOps harness on AgentCore Runtime

This chapter answers one operational question with a Strands Graph on Amazon Bedrock AgentCore Runtime. The orchestrator reads the private application logs and asks the AWS DevOps Agent about your AWS resources. The security reviewer checks the DevOps Agent's findings and the proposed fix. A small decision tree then turns the review into one decision, and the harness writes the final answer from it.

## Process

```mermaid
flowchart LR
    you["You<br/>cli.py"] -- "invoke_agent_runtime<br/>SigV4, your credentials" --> orch
    subgraph runtime["AgentCore Runtime microVM: one Strands Graph"]
        orch["orchestrator<br/>create_harness()<br/>Claude Sonnet 5<br/>returns a Diagnosis"]
        logs["logs_mcp.py<br/>stdio MCP server<br/>mocked logs"]
        rev["security_review<br/>create_harness()<br/>Claude Opus 5.5<br/>returns a Review"]
        dec{"decide()"}
        orch -- "logs_* tools" --> logs
        orch -- "a fix is proposed" --> rev
        rev -- "REJECT, first time" --> orch
        orch -- "no fix" --> dec
        rev -- "APPROVE, CONDITIONS,<br/>or second REJECT" --> dec
    end
    orch -- "devops_* tools<br/>MCP over HTTPS, SigV4, runtime role" --> devops["AWS DevOps Agent<br/>remote MCP server<br/>your Agent Space"]
    dec -- "final_response()" --> you
```

You run `uv run cli.py` on your laptop and type a question, for example "Checkout customers are seeing errors in the last 30 minutes. What is the cause and the fix?" These things then happen:

1. `cli.py` sends the question to the runtime in one SigV4-signed call.
2. The `[orchestrator]` step starts. In its first turn it starts a DevOps Agent investigation of the AWS side with `devops_investigate`, and it reads the private logs with the `logs_` tools while the investigation runs. It checks the investigation with `devops_get_task` until it completes, then reads the findings with `devops_list_executions` and `devops_list_journal_records`. The investigation takes 5 to 8 minutes. It returns a `Diagnosis`: the cause, the log evidence, what the DevOps Agent found, a proposed fix and a rollback.
3. If the `Diagnosis` proposes a fix, the `[security_review]` step starts. The reviewer returns a `Review` with the verdict `APPROVE`, `APPROVE_WITH_CONDITIONS` or `REJECT`, and its findings and conditions.
4. If the verdict is `REJECT` for the first time, the graph sends the review back to the orchestrator, which revises the fix. The reviewer then checks the new `Diagnosis`.
5. `decide()` picks one decision, and `cli.py` prints it as `[decision] ...`. The final answer follows, with the cause, the evidence, the DevOps Agent's findings, the fix, the rollback and the review.

The terminal prints one line for each step and each tool call:

```text
[orchestrator]
  -> devops_investigate
  -> logs_recent_errors
  -> devops_get_task
  -> devops_list_journal_records
[security_review]

[decision] apply_with_conditions
```

One question takes about 3 minutes, and most of that time is the DevOps Agent. A revision adds about 1 to 2 minutes. Type `/state` to see the models, tools, loop cycles and tokens.

## Components

`cli.py` is the chat client that you run. It reads the runtime ARN from the `DevOpsHarness` stack, starts one `runtimeSessionId` for the run, and sends each prompt with `invoke_agent_runtime`. It prints the step, tool and decision chunks, and then the final answer. It runs no agent and no model on your laptop.

AgentCore Runtime runs `agent.py` and `logs_mcp.py` from a code zip. Each `runtimeSessionId` gets its own microVM, so the agent objects in that microVM hold the conversation. Nothing is stored after the session ends.

The graph is a Strands `Graph`, built with `GraphBuilder`. It has two nodes, `orchestrator` and `security_review`, and two conditional edges. A node starts only when an edge into it is true, so the edges are the decision tree. The graph allows at most four node runs and 900 seconds.

The orchestrator is a `create_harness()` agent on Claude Sonnet 5. Its tools are the three `logs_` tools and the three `devops_` tools, and it has no shell and no file tools. It must return a `Diagnosis`, a Pydantic model that Strands enforces as structured output. The graph passes the `Diagnosis` to the reviewer as JSON.

`logs_mcp.py` is a local MCP server that the orchestrator starts as a child process over stdio. It offers `list_services`, `search_logs` and `recent_errors`, and it returns one mocked incident with times relative to now. A payments deploy lowers the database pool from 50 to 5, `/charge` times out, and checkout returns 502. One line leaks a customer email, so the reviewer has a real finding. To use real logs, keep the three tool signatures and replace `LOGS`.

The AWS DevOps Agent is a managed agent that AWS runs. It sees the resources in your Agent Space. The orchestrator reaches it through its official remote MCP server at `https://connect.aidevops.<region>.api.aws/mcp`, with Strands' `MCPClient`. Of the 35 tools the server offers, `agent.py` allows four: `investigate`, `get_task`, `list_executions` and `list_journal_records`. The `pin_agent_space()` hook waits 30 seconds before each `get_task` call, so the model checks the investigation about every 30 seconds and not in a tight loop.

The security reviewer is a second `create_harness()` agent on Claude Opus 5.5, a larger model than the orchestrator. It has no tools. It checks the DevOps Agent's findings and the proposed fix for wider permissions, personal data, weaker authentication or encryption, a change that cannot be undone, and a fix that the evidence does not support. It must return a `Review`.

The decision tree is three plain functions in `agent.py`. `fix_proposed()` and `rejected_once()` are the edge conditions. `decide()` reads the last `Diagnosis` and `Review` and returns one of four decisions:

| Decision | When |
|---|---|
| `no_change` | The `Diagnosis` has no proposed fix, so no review runs. |
| `apply` | The reviewer returned `APPROVE`. |
| `apply_with_conditions` | The reviewer returned `APPROVE_WITH_CONDITIONS`. |
| `escalate` | The reviewer returned `REJECT` twice, or no usable `Diagnosis` or `Review` exists. A human must decide. |

`final_response()` writes the answer from the decision, the `Diagnosis` and the `Review`. It is code, not a model, so the answer always has the same sections.

## SigV4 authentication

Every call in this chapter is signed with SigV4, the AWS request signing scheme. No token or API key exists in the chapter. Two identities sign the calls:

1. Your credentials sign `invoke_agent_runtime` from `cli.py`. Boto3 uses the same credentials as the AWS CLI.
2. The runtime execution role signs every call that the agents make: the two Bedrock models and the DevOps Agent MCP server. `mcp-proxy-for-aws`, the AWS library for SigV4 MCP, does the signing for `MCPClient` with the service name `aidevops`.

The role allows only these actions:

| Statement | Actions | Resource |
|---|---|---|
| `TheTwoModels` | `bedrock:InvokeModel`, `bedrock:InvokeModelWithResponseStream` | The Sonnet 5 and Opus 5.5 inference profiles and their foundation models |
| `DevOpsAgentMcp` | `aidevops:CreateBacklogTask`, `GetBacklogTask`, `ListExecutions`, `ListJournalRecords` | The one Agent Space in `AGENT_SPACE_ID` |

In SigV4 mode, each DevOps Agent tool call names its Agent Space in the `agent_space_id` argument. The role can reach only one space, but the model could still pick a different id. A Strands `BeforeToolCallEvent` hook sets that argument on every `devops_` call, so the call always goes to the configured space.

## Code walkthrough

The DevOps Agent is one `MCPClient`. The AWS library opens the transport and signs each request:

```python
MCPClient(
    lambda: aws_iam_streamablehttp_client(
        endpoint=f"https://connect.aidevops.{DEVOPS_REGION}.api.aws/mcp",
        aws_service="aidevops",
        aws_region=DEVOPS_REGION,
        timeout=120,
    ),
    prefix="devops",
    tool_filters={"allowed": DEVOPS_TOOLS},
    startup_timeout=60,
)
```

The hook pins the Agent Space before each DevOps tool call runs:

```python
async def pin_agent_space(event: BeforeToolCallEvent) -> None:
    name = event.tool_use["name"]
    if name.startswith("devops_"):
        event.tool_use["input"]["agent_space_id"] = AGENT_SPACE_ID
    if name == "devops_get_task":
        await asyncio.sleep(POLL_SECONDS)
```

Each agent must return a Pydantic model. The orchestrator gets the logs server and the DevOps Agent as tools:

```python
orchestrator = create_harness(
    model=ORCHESTRATOR_MODEL,
    instructions=ORCHESTRATOR_INSTRUCTIONS,
    builtin_tools=[],
    tools=devops_mcp(),
    mcp_servers=LOGS_MCP,
    structured_output_model=Diagnosis,
    ...
)
```

The graph wires the two agents with the decision tree as its edge conditions:

```python
builder = GraphBuilder()
builder.add_node(orchestrator, "orchestrator")
builder.add_node(reviewer, "security_review")
builder.add_edge("orchestrator", "security_review", condition=fix_proposed)
builder.add_edge("security_review", "orchestrator", condition=rejected_once)
builder.set_entry_point("orchestrator")
builder.set_max_node_executions(2 * MAX_REVIEWS)
graph = builder.build()
```

`decide()` turns the last structured outputs into one decision:

```python
def decide(state: GraphState) -> str:
    found, verdict = diagnosis(state), review(state)
    if found is None:
        return "escalate"
    if not found.proposed_fix:
        return "no_change"
    if verdict is None or state.execution_order[-1].node_id != "security_review":
        return "escalate"
    return {"APPROVE": "apply", "APPROVE_WITH_CONDITIONS": "apply_with_conditions"}.get(
        verdict.verdict, "escalate")
```

The entrypoint streams the graph's events, and then the decision and the final answer:

```python
async for event in graph.stream_async(payload["prompt"]):
    if event.get("type") == "multiagent_node_start":
        yield {"node": event["node_id"]}
    elif event.get("type") == "multiagent_node_stream":
        ...  # yield {"tool": name} when a tool call starts
yield {"decision": decide(graph.state)}
yield final_response(graph.state)
```

## Deploy

1. Copy `devops.env.example` to `devops.env`, and set `AGENT_SPACE_ID` to the id or the name of your Agent Space. `devops.env` is not committed.
2. If the Agent Space is not in `us-east-1`, set `DEVOPS_AGENT_REGION`.
3. Run `uv sync`, and then `uv run deploy.py`. `deploy.py` turns the space name into its id on your laptop, builds the linux/arm64 code zip, and deploys the `DevOpsHarness` stack.
4. Run `uv run cli.py`, and ask a question.
5. To remove the stack, run `npx aws-cdk destroy` in the chapter folder.

Without `AGENT_SPACE_ID`, the stack deploys without the `DevOpsAgentMcp` statement, and the orchestrator runs with only the logs tools. The `Diagnosis` then says that the DevOps Agent was unavailable.

## Appendix A: What Strands harness is

`create_harness()` from the `strands_harness` package builds a Strands `Agent` with the parts that a long-running agent needs: the model loop, context management, optional built-in tools, sessions, memory, skills and approval prompts. This chapter turns off sessions, memory, skills and approval prompts, because the runtime is headless and one microVM is one session. It also passes `builtin_tools=[]`, so no agent can run commands or write files on the runtime. What remains is the loop, the MCP tools and structured output. Context management stays on, so a large DevOps Agent answer can appear as a `retrieve_offloaded_content` call in the terminal.
