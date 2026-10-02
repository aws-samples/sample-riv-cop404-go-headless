# 02 · DevOps harness

This chapter builds a custom DevOps harness on AgentCore Runtime. Three agents answer one
operational question, for example "Checkout customers are seeing errors. What is the cause and the
fix?" Each agent sees something the others cannot.

| Agent | Built with | Model | What it sees |
|---|---|---|---|
| Orchestrator | `create_harness()` in `agent.py` | Claude Sonnet 5 | The private application logs, through the MCP server in `logs_mcp.py` |
| AWS DevOps Agent | A remote agent behind its managed MCP endpoint, loaded with Strands `MCPClient` | Managed by AWS | Your AWS resources: alarms, deployments, topology |
| Security reviewer | `create_harness()` in `agent.py` | Claude Opus 5.5 | Only the `Diagnosis` that the orchestrator returns |

A Strands `Graph` runs the question in order:

1. The orchestrator reads the private logs, asks the DevOps Agent about the AWS side, and returns a
   `Diagnosis`: the cause, the log evidence, the DevOps Agent's findings and a proposed fix.
2. If it proposes a fix, the security reviewer checks the DevOps Agent's findings and the fix, and
   returns a `Review`: `APPROVE`, `APPROVE_WITH_CONDITIONS` or `REJECT`.
3. The first `REJECT` sends the fix back to the orchestrator once to revise it.
4. `decide()` picks `no_change`, `apply`, `apply_with_conditions` or `escalate`, and
   `final_response()` writes the answer from the decision, the `Diagnosis` and the `Review`.

The graph's conditional edges are the decision tree. Neither harness agent gets the shell or file
tools. [architecture.md](architecture.md) explains each part.

Every call is signed with SigV4. You sign `invoke_agent_runtime` with your own AWS credentials. The
runtime execution role signs the Bedrock calls and the MCP calls to the DevOps Agent. The AWS library
`mcp-proxy-for-aws` does that signing for `MCPClient`, and a Strands `BeforeToolCallEvent` hook sends
every `devops_` call to your Agent Space. No token or API key exists anywhere in the chapter.

The log data is mocked. `logs_mcp.py` returns one incident that involves the `payments`, `checkout`
and `catalog` services, with times relative to now. To use real logs, keep its three tool signatures
and replace `LOGS` with a reader for your log store.

## Prerequisites

1. [uv](https://docs.astral.sh/uv/) and Node.js for `npx aws-cdk`.
2. AWS credentials for a Region in the US. The examples use `us-west-2`.
3. Amazon Bedrock access to `us.anthropic.claude-sonnet-5` and `us.anthropic.claude-opus-5-5`.
4. A CDK bootstrap in that account and Region. Run `npx aws-cdk bootstrap` once.
5. An AWS DevOps Agent Space. Without one, the orchestrator runs without the `devops_` tools.

## Configure the Agent Space

1. Copy `devops.env.example` to `devops.env`. `devops.env` is not committed.
2. Set `AGENT_SPACE_ID` to the id or the name of the Agent Space. To list your Agent Spaces, run
   `aws devops-agent list-agent-spaces --region us-east-1`.
3. If the Agent Space is not in `us-east-1`, set `DEVOPS_AGENT_REGION`.

`deploy.py` turns a name into the id on your laptop, so the runtime role never lists Agent Spaces.
The role gets `aidevops:CreateBacklogTask`, `GetBacklogTask`, `ListExecutions` and `ListJournalRecords`
on that one Agent Space. These are the actions behind the four tools that `agent.py` allows:
`devops_investigate`, `devops_get_task`, `devops_list_executions` and `devops_list_journal_records`.
A DevOps Agent investigation takes 5 to 8 minutes, so one question takes about 10 minutes.

## Run it

```bash
cd 02-devops-harness
uv sync
uv run deploy.py      # deploy the DevOpsHarness stack
uv run cli.py         # ask a question
```

`cli.py` prints each graph step, each tool call, the decision, and then the final answer:

```text
[orchestrator]
  -> devops_investigate
  -> logs_recent_errors
  -> devops_get_task
  -> devops_list_journal_records
[security_review]

[decision] apply_with_conditions

## Decision: apply_with_conditions
...
```

To run without a deploy, start `uv run agent.py` and post to it on port 8080. It needs your AWS
credentials and, for the DevOps Agent, the Agent Space id (not its name) in `AGENT_SPACE_ID`:

```bash
curl -s localhost:8080/invocations -d '{"prompt": "Checkout customers are seeing errors. Why?"}'
```

## Known limits

1. The logs are mocked, so the DevOps Agent finds no AWS resources for the mocked `payments`
   service. The orchestrator says that the AWS side does not confirm the cause.
2. The DevOps Agent MCP server offers 35 tools. `agent.py` allows three. The 5 to 8 minute
   `investigate` tool needs polling, so it is not in this first version.
3. One question takes about 3 minutes. Most of that time is the DevOps Agent. A revision after a
   `REJECT` adds about 1 to 2 minutes.
