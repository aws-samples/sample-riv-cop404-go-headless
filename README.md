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
| [03 · DevOps Agent round trip](03-devops-agent-roundtrip/) | Your orchestrator hands the AWS DevOps Agent a whole investigation over A2A, and DevOps Agent calls your own specialist agent over A2A |

Chapters 01 and 02 have the same shape. `agent.py` is the code that runs on AgentCore Runtime. `deploy.py`
builds a code zip and deploys a CDK stack, so you need neither Docker nor Finch. `cli.py` runs on your
laptop and calls the runtime with your own AWS credentials. `architecture.md` explains the design and
walks through the code. Chapter 03 splits its code across more files, and its README lists them in
reading order. Read the chapters in order, because each one adds to the one before it.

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

## Chapter 03: the DevOps Agent round trip

Chapter 03 runs A2A in both directions. Chapter 02 calls the DevOps Agent over MCP, and its
orchestrator keeps the reasoning loop. Chapter 03 hands the loop over:

1. Your incident orchestrator (`orchestrator.py`) hands the DevOps Agent the whole investigation
   over A2A, then follows up on one chat thread about the findings.
2. During the investigation, the DevOps Agent calls a specialist agent that you deployed on
   AgentCore Runtime and registered with the Agent Space. The specialist knows what no AWS API
   knows: owners, on-call, promotion order, change freezes and the rollback rule.

The chapter also creates an Agent Space, `COP404-AgentSpace`, with the two IAM roles it needs, so
an empty account can run chapter 02 too. Its stacks deploy to `us-east-1` by default. Set
`COP404_REGION=us-west-2` to use the other Region that has both DevOps Agent and AgentCore.

To learn the chapter, read these files in order:

1. [README.md](03-devops-agent-roundtrip/README.md) explains MCP versus A2A, the specialist, the
   known limits and the details that fail at runtime.
2. [architecture.md](03-devops-agent-roundtrip/architecture.md) explains what happens during a
   round trip.
3. [specialist/agent.py](03-devops-agent-roundtrip/specialist/agent.py) is the specialist, and
   [orchestrator.py](03-devops-agent-roundtrip/orchestrator.py) with
   [a2a_delegate.py](03-devops-agent-roundtrip/a2a_delegate.py) is the orchestrator.

To run the chapter, use these commands:

```bash
cd 03-devops-agent-roundtrip
uv sync
uv run deploy.py           # deploy COP404-AgentSpace and COP404-Specialist, write roundtrip.env
source roundtrip.env
uv run register.py         # once: register the specialist with the Agent Space
uv run test.py             # four checks: space, runtime, card, registration
uv run cli.py --chat       # a quick check: DevOps Agent answers at once and calls the specialist
uv run orchestrator.py     # the round trip, 10 to 15 minutes
npx aws-cdk destroy --all  # remove the stacks
```

Run `register.py` only once. A second run registers a second remote agent with the same name. If
`test.py` already reports a registered remote agent, skip it.

## Run all three chapters for the A2A demo

The three chapters build one on-call responder three ways: a simple harness (01), your own
orchestrator that calls the DevOps Agent over MCP (02), and a hand-off to the DevOps Agent over
A2A, with your specialist called back over A2A (03). To demo them together, share one Agent Space
between chapters 02 and 03. Chapter 03 creates it, so deploy chapter 03 before chapter 02.

1. Deploy and check chapter 01. It needs no Agent Space.

   ```bash
   cd 01-simple-strands-harness
   uv sync && uv run deploy.py && uv run test.py
   cd ..
   ```

2. Deploy chapter 03. This creates the Agent Space and the specialist and registers the
   specialist.

   ```bash
   cd 03-devops-agent-roundtrip
   uv sync && uv run deploy.py
   source roundtrip.env
   uv run register.py         # once; skip it if test.py already finds a remote agent
   uv run test.py
   echo $AGENT_SPACE_ID       # chapter 02 uses this Agent Space
   cd ..
   ```

3. Optional: deploy the demo workload, so the investigations find real evidence. The stack
   `COP404-DemoWorkload` is a `checkout-service` on ECS in `prod-us-east-1`, broken on purpose.
   Run the three deploys in this order, because CloudFormation waits for the ECS service to be
   stable. [stacks/demo_workload.py](03-devops-agent-roundtrip/stacks/demo_workload.py) explains
   each step.

   ```bash
   cd 03-devops-agent-roundtrip
   npx aws-cdk deploy COP404-DemoWorkload -c demo-workload=true -c pool-size=50 -c health-path=/
   npx aws-cdk deploy COP404-DemoWorkload -c demo-workload=true -c health-path=/
   npx aws-cdk deploy COP404-DemoWorkload -c demo-workload=true
   cd ..
   ```

4. Point chapter 02 at the same Agent Space and deploy it. In `devops.env`, set
   `AGENT_SPACE_ID` to the value from step 2, and set `DEVOPS_AGENT_REGION` to the Region of
   chapter 03, `us-east-1` by default.

   ```bash
   cd 02-devops-harness
   cp devops.env.example devops.env   # then set AGENT_SPACE_ID and DEVOPS_AGENT_REGION
   uv sync && uv run deploy.py
   cd ..
   ```

5. Run the demo. Chapter 01 opens a chat. Chapter 02 waits for a question at the `>` prompt, for
   example the checkout incident. Chapter 03 asks its default checkout incident question:

   ```bash
   (cd 01-simple-strands-harness && uv run cli.py)       # the simple harness
   (cd 02-devops-harness && uv run cli.py)               # MCP: your loop calls DevOps Agent
   (cd 03-devops-agent-roundtrip && source roundtrip.env && uv run orchestrator.py)
                                                         # A2A: DevOps Agent owns the loop
   ```

   A DevOps Agent investigation takes 5 to 12 minutes, so chapters 02 and 03 each take about
   10 to 15 minutes a question. For a live demo, use `uv run orchestrator.py --step` to pause
   before each turn, or `--investigation <id>` to start from an investigation that has finished.
   `uv run cli.py --chat` in chapter 03 answers in about a minute and still shows the DevOps Agent
   calling your specialist.

6. Remove the stacks when you finish. Remove chapter 02 before chapter 03, because chapter 02
   uses the Agent Space that chapter 03 owns. `--all` in chapter 03 does not include the demo
   workload, so remove it on its own.

   ```bash
   (cd 02-devops-harness && npx aws-cdk destroy)
   (cd 03-devops-agent-roundtrip && npx aws-cdk destroy COP404-DemoWorkload -c demo-workload=true)
   (cd 03-devops-agent-roundtrip && npx aws-cdk destroy --all)
   (cd 01-simple-strands-harness && npx aws-cdk destroy)
   ```

## Prerequisites

You need these items for every chapter:

1. [uv](https://docs.astral.sh/uv/) and Node.js for `npx`.
2. AWS credentials and a US Region in your environment or `~/.aws`. A chapter deploys to whichever
   account and Region those credentials point to. The examples use `us-west-2`. Chapter 03
   deploys to `us-east-1` unless you set `COP404_REGION`.
3. A CDK bootstrap in that account and Region. Run `npx aws-cdk bootstrap` once, from any chapter
   folder.
4. Amazon Bedrock model access in that Region. Every chapter uses Claude Sonnet 5 through the
   `us.anthropic.claude-sonnet-5` inference profile. Chapter 02 also uses Claude Opus 5.5 through
   `us.anthropic.claude-opus-5-5`.
5. For chapter 02, an AWS DevOps Agent Space. Chapter 03 creates one, or you can use one that you
   already have. Without one, the chapter 02 orchestrator runs without the DevOps Agent tools.
6. For chapter 03, permission to create an Agent Space, and to register a remote agent with the
   DevOps Agent and associate it with the Agent Space.

Each chapter deploys its own stacks, so you can run one chapter without the others. Remove a stack
when you finish with it, because a deployed runtime keeps its IAM role and logs.

## Security

See [CONTRIBUTING](CONTRIBUTING.md#security-issue-notifications) for more information.

## License

This library is licensed under the MIT-0 License. See the LICENSE file.
