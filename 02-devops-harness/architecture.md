# A DevOps harness on AgentCore Runtime

This chapter answers one operational question with three agents on Amazon Bedrock AgentCore Runtime. The orchestrator reads the private application logs. The AWS DevOps Agent reads your AWS resources. The security reviewer checks the proposed fix before you see it.

## Process

```mermaid
flowchart LR
    you["You<br/>cli.py"] -- "invoke_agent_runtime<br/>SigV4, your credentials" --> orch
    subgraph runtime["AgentCore Runtime microVM"]
        orch["Orchestrator<br/>create_harness()<br/>Claude Sonnet 5"]
        logs["logs_mcp.py<br/>stdio MCP server<br/>mocked logs"]
        rev["security_review<br/>create_harness()<br/>Claude Opus 5.5"]
        orch -- "logs_* tools" --> logs
        orch -- "Agent.as_tool()" --> rev
    end
    orch -- "devops_* tools<br/>MCP over HTTPS, SigV4, runtime role" --> devops["AWS DevOps Agent<br/>remote MCP server<br/>your Agent Space"]
```

You run `uv run cli.py` on your laptop and type a question, for example "Checkout customers are seeing errors in the last 30 minutes. What is the cause and the fix?" These things then happen:

1. `cli.py` sends the question to the runtime in one SigV4-signed call. The terminal prints one line for each tool call, for example `-> logs_recent_errors`.
2. The orchestrator reads the private logs with the `logs_` tools and finds the times, services and errors.
3. The orchestrator asks the DevOps Agent about the AWS side with `devops_chat`: alarms, deployments and resource health. It asks at most twice. It also reads `devops_list_recommendations`.
4. The orchestrator sends its proposed fix and the evidence to `security_review`. The reviewer answers APPROVE, APPROVE WITH CONDITIONS or REJECT, with its findings.
5. The answer streams back to the terminal: the cause, the evidence with log times, the fix and the security verdict.

One full question takes about 3 to 4 minutes, and most of that time is the DevOps Agent. The same `cli.py` session keeps the conversation, so a follow-up question uses the earlier answer. Type `/state` to see the models, tools, loop cycles and tokens.

## Components

`cli.py` is the chat client that you run. It reads the runtime ARN from the `DevOpsHarness` stack, starts one `runtimeSessionId` for the run, and sends each prompt with `invoke_agent_runtime`. It runs no agent and no model on your laptop.

AgentCore Runtime runs `agent.py` and `logs_mcp.py` from a code zip. Each `runtimeSessionId` gets its own microVM, so the orchestrator object in that microVM holds the conversation. Nothing is stored after the session ends.

The orchestrator is a `create_harness()` agent on Claude Sonnet 5. It gets the Strands loop and context management, but no shell and no file tools. Its tools are the three `logs_` tools, the three `devops_` tools and `security_review`. Its instructions require a security review before it proposes any change.

`logs_mcp.py` is a local MCP server that the orchestrator starts as a child process over stdio. It offers `list_services`, `search_logs` and `recent_errors`, and it returns one mocked incident with times relative to now. A payments deploy lowers the database pool from 50 to 5, `/charge` times out, and checkout returns 502. One line leaks a customer email, so the reviewer has a real finding. To use real logs, keep the three tool signatures and replace `LOGS`.

The AWS DevOps Agent is a managed agent that AWS runs. It sees the resources in your Agent Space. The orchestrator reaches it through its official remote MCP server at `https://connect.aidevops.<region>.api.aws/mcp`, with Strands' `MCPClient`. Of the 35 tools the server offers, `agent.py` allows three: `chat`, `list_recommendations` and `get_recommendation`.

The security reviewer is a second `create_harness()` agent on Claude Opus 5.5, a larger model than the orchestrator. It has no tools. It judges only the proposal and the evidence that the orchestrator sends. `reviewer.as_tool()` gives it to the orchestrator as the `security_review` tool.

## SigV4 authentication

Every call in this chapter is signed with SigV4, the AWS request signing scheme. No token or API key exists in the chapter. Two identities sign the calls:

1. Your credentials sign `invoke_agent_runtime` from `cli.py`. Boto3 uses the same credentials as the AWS CLI.
2. The runtime execution role signs every call that the agents make: the two Bedrock models and the DevOps Agent MCP server. `mcp-proxy-for-aws`, the AWS library for SigV4 MCP, does the signing for `MCPClient` with the service name `aidevops`.

The role allows only these actions:

| Statement | Actions | Resource |
|---|---|---|
| `TheTwoModels` | `bedrock:InvokeModel`, `bedrock:InvokeModelWithResponseStream` | The Sonnet 5 and Opus 5.5 inference profiles and their foundation models |
| `DevOpsAgentMcp` | `aidevops:CreateChat`, `SendMessage`, `ListRecommendations`, `GetRecommendation` | The one Agent Space in `AGENT_SPACE_ID` |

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
def pin_agent_space(event: BeforeToolCallEvent) -> None:
    if event.tool_use["name"].startswith("devops_"):
        event.tool_use["input"]["agent_space_id"] = AGENT_SPACE_ID
```

The reviewer becomes a tool of the orchestrator, and the logs server is a local MCP server:

```python
orchestrator = create_harness(
    model=ORCHESTRATOR_MODEL,
    instructions=ORCHESTRATOR_INSTRUCTIONS,
    builtin_tools=[],
    tools=[reviewer.as_tool()] + devops_mcp(),
    mcp_servers=LOGS_MCP,
    session=False,
    ...
)
orchestrator.hooks.add_callback(BeforeToolCallEvent, pin_agent_space)
```

The entrypoint streams the reply and sends one `{"tool": name}` chunk when a tool call starts. `cli.py` prints those chunks as the `->` lines:

```python
async for event in orchestrator.stream_async(payload["prompt"]):
    start = event.get("event", {}).get("contentBlockStart", {}).get("start", {})
    if "toolUse" in start:
        yield {"tool": start["toolUse"]["name"]}
    elif "data" in event:
        yield event["data"]
```

## Deploy

1. Copy `devops.env.example` to `devops.env`, and set `AGENT_SPACE_ID` to the id or the name of your Agent Space. `devops.env` is not committed.
2. If the Agent Space is not in `us-east-1`, set `DEVOPS_AGENT_REGION`.
3. Run `uv sync`, and then `uv run deploy.py`. `deploy.py` turns the space name into its id on your laptop, builds the linux/arm64 code zip, and deploys the `DevOpsHarness` stack.
4. Run `uv run cli.py`, and ask a question.
5. To remove the stack, run `npx aws-cdk destroy` in the chapter folder.

Without `AGENT_SPACE_ID`, the stack deploys without the `DevOpsAgentMcp` statement, and the orchestrator runs with only the logs tools and the reviewer.

## Appendix A: What Strands harness is

`create_harness()` from the `strands_harness` package builds a Strands `Agent` with the parts that a long-running agent needs: the model loop, context management, optional built-in tools, sessions, memory, skills and approval prompts. This chapter turns off sessions, memory, skills and approval prompts, because the runtime is headless and one microVM is one session. It also passes `builtin_tools=[]`, so no agent can run commands or write files on the runtime. What remains is the loop, the MCP tools, and the reviewer as a tool.
