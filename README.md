# Go headless: Managed harness to composable DevOps orchestration

## Abstract

Your AI agents need production-grade orchestration, but should you own the loop or let AWS
handle it? We build one on-call responder three ways: an Amazon Bedrock AgentCore harness for a managed
loop with built-in memory and tool routing, AgentCore Runtime for full control, and AWS DevOps Agent as
a batteries-included DevOps harness. Then we build the shape most teams land in: your own orchestrator,
DevOps Agent composed in headless over remote MCP and A2A. Bring your challenges and leave with
patterns for building composable, robust pipelines that automate complex DevOps workflows end-to-end.

## Chapters

Each chapter is a folder that deploys on its own with the AWS CDK. Every chapter puts the agent behind
an AWS API instead of a terminal, so a program calls it with an IAM role and each session is isolated.
Chapter 01 explains that choice in its
[rationale](01-simple-strands-harness/README.md#rationale-why-not-a-coding-cli-on-a-remote-box).


| Chapter                                                   | What it shows                                                                             |
| --------------------------------------------------------- | ----------------------------------------------------------------------------------------- |
| [01 · Simple Strands harness](01-simple-strands-harness/) | A simple Strands harness deployed on AgentCore Runtime, with SigV4 auth and session state |
| [02 · DevOps harness](02-devops-harness/)                 | An orchestrator that combines private logs, the AWS DevOps Agent over remote MCP, and a security reviewer |

Every chapter has the same shape. `agent.py` is the code that runs on AgentCore Runtime. `deploy.py`
builds a code zip and deploys a CDK stack, so you need neither Docker nor Finch. `cli.py` runs on your
laptop and calls the runtime with your own AWS credentials. `architecture.md` explains the design and
walks through the code. Read the chapters in order, because each one adds to the one before it.

## Chapter 01: a simple Strands harness

Chapter 01 is the smallest harness that is still a harness: one Strands agent, two tools, SigV4
authentication and a session state that you can read. Each `cli.py` run is one runtime session, and
each session gets its own microVM, so the notes that one session saves are on a disk that no other
session can read.

To learn the chapter, read these files in order:

1. [README.md](01-simple-strands-harness/README.md) explains why the agent sits behind an AWS API
   and not on a remote box with a coding CLI.
2. [architecture.md](01-simple-strands-harness/architecture.md) explains the design, with diagrams.
3. [agent.py](01-simple-strands-harness/agent.py) is the agent, its tools and its entrypoint.

To run the chapter, use these commands:

```bash
cd 01-simple-strands-harness
uv sync
uv run deploy.py         # deploy the SimpleStrandsHarness stack, about a minute
uv run cli.py            # chat, then /history, /state, or exit
uv run test.py           # check the loop, the tools, the session disk and the history
npx aws-cdk destroy      # remove the stack
```

## Chapter 02: the DevOps harness

Chapter 02 builds your own DevOps orchestrator and composes the AWS DevOps Agent into it, headless.
Three agents answer one operational question, for example "Checkout customers are seeing errors.
What is the cause and the fix?" A Strands `Graph` runs them in order, and its conditional edges are
the decision tree:

1. The orchestrator (Claude Sonnet 5) reads private logs through a local MCP server and starts a
   DevOps Agent investigation through the DevOps Agent remote MCP endpoint. It returns a diagnosis
   with a proposed fix.
2. The security reviewer (Claude Opus 5.5) checks the DevOps Agent's findings and the fix. It
   answers approve, approve with conditions, or reject. The first reject sends the fix back once.
3. Code, not a model, picks the decision (`no_change`, `apply`, `apply_with_conditions` or
   `escalate`) and writes the final answer.

The private logs are mocked in `logs_mcp.py`, so no extra AWS service is deployed for them.

To learn the chapter, read these files in order:

1. [README.md](02-devops-harness/README.md) explains the three agents, the Agent Space settings and
   the known limits.
2. [architecture.md](02-devops-harness/architecture.md) explains the graph, the SigV4 identities and
   the IAM grants, and walks through the code.
3. [agent.py](02-devops-harness/agent.py) is the graph, and
   [logs_mcp.py](02-devops-harness/logs_mcp.py) is the mocked logs server.

To run the chapter, you need an AWS DevOps Agent Space. Copy `devops.env.example` to `devops.env`
and set `AGENT_SPACE_ID` to the id or the name of your Agent Space. Then use these commands:

```bash
cd 02-devops-harness
cp devops.env.example devops.env    # then set AGENT_SPACE_ID
uv sync
uv run deploy.py                    # deploy the DevOpsHarness stack
uv run cli.py                       # type a question at the > prompt
npx aws-cdk destroy                 # remove the stack
```

`cli.py` prints each graph step, each tool call and the decision, then the final answer. A DevOps
Agent investigation takes 5 to 8 minutes, so one question takes about 10 minutes.

## Prerequisites

You need these items for every chapter:

1. [uv](https://docs.astral.sh/uv/) and Node.js for `npx`.
2. AWS credentials and a US Region in your environment or `~/.aws`. A chapter deploys to whichever
   account and Region those credentials point to. The examples use `us-west-2`.
3. A CDK bootstrap in that account and Region. Run `npx aws-cdk bootstrap` once, from any chapter
   folder.
4. Amazon Bedrock model access in that Region. Every chapter uses Claude Sonnet 5 through the
   `us.anthropic.claude-sonnet-5` inference profile. Chapter 02 also uses Claude Opus 5.5 through
   `us.anthropic.claude-opus-5-5`.
5. For chapter 02 only, an AWS DevOps Agent Space. Without one, the orchestrator runs without the
   DevOps Agent tools.

Each chapter deploys its own stack, so you can run one chapter without the others. Remove a stack
when you finish with it, because a deployed runtime keeps its IAM role and logs.

## Security

See [CONTRIBUTING](CONTRIBUTING.md#security-issue-notifications) for more information.

## License

This library is licensed under the MIT-0 License. See the LICENSE file.
