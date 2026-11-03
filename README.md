# Go headless: Managed harness to composable DevOps orchestration

## Abstract

Your AI agents need production-grade orchestration, but should you own the loop or let AWS
handle it? We build one on-call responder three ways: an Amazon Bedrock AgentCore harness for a managed
loop with built-in memory and tool routing, AgentCore Runtime for full control, and AWS DevOps Agent as
a batteries-included DevOps harness. Then we build the shape most teams land in: your own orchestrator,
DevOps Agent composed in headless over remote MCP and A2A. Bring your challenges and leave with
patterns for building composable, robust pipelines that automate complex DevOps workflows end-to-end.

## Prerequisites

You need these items for every chapter:

1. [uv](https://docs.astral.sh/uv/) and Node.js for `npx`. Chapter 03 pins the Node.js version in
   `.node-version`.
2. AWS credentials and a US Region in your environment or `~/.aws`. Chapters 01 and 02 deploy to
   whichever account and Region those credentials point to; the examples use `us-west-2`. Chapter 03
   deploys to `us-east-1` unless you set `COP404_REGION=us-west-2`, the other Region that has both
   DevOps Agent and AgentCore.
3. A CDK bootstrap in each account and Region you deploy to. Run `npx aws-cdk bootstrap` once, from
   any chapter folder.
4. Amazon Bedrock model access in that Region. Every chapter uses Claude Sonnet 5 through the
   `us.anthropic.claude-sonnet-5` inference profile. Chapter 02 also uses Claude Opus 5.5 through
   `us.anthropic.claude-opus-5-5`.
5. For chapter 02, an AWS DevOps Agent Space. Chapter 03 creates one, or you can use one that you
   already have. Without one, the chapter 02 orchestrator runs without the DevOps Agent tools.
6. For chapter 03, permission to create an Agent Space, and to register a remote agent with the
   DevOps Agent and associate it with the Agent Space.

No chapter needs Docker or Finch. Each one deploys its code as an AgentCore code zip of Linux arm64
wheels.

## Chapters

Each chapter is a folder that deploys on its own with the AWS CDK. Every chapter puts the agent behind
an AWS API instead of a terminal, so a program calls it with an IAM role and each session is isolated.
Chapter 01 explains that choice in its
[rationale](01-simple-strands-harness/architecture.md#rationale-why-not-a-coding-cli-on-a-remote-box).
This README has the diagrams and the steps to deploy, test and run each chapter. Each chapter's
`architecture.md` explains what happens inside it and walks through the code.

| Chapter | What it shows | Details |
| --- | --- | --- |
| [01 · Simple Strands harness](#chapter-01-a-simple-strands-harness) | A simple Strands harness deployed on AgentCore Runtime, with SigV4 auth and session state | [architecture.md](01-simple-strands-harness/architecture.md) |
| [02 · DevOps harness](#chapter-02-the-devops-harness) | Your orchestrator combines private logs, the AWS DevOps Agent over remote MCP, and a security reviewer | [architecture.md](02-devops-harness/architecture.md) |
| [03 · DevOps Agent round trip](#chapter-03-the-devops-agent-round-trip) | Your orchestrator hands the AWS DevOps Agent a whole investigation over A2A, and DevOps Agent calls your own specialist agent over A2A | [architecture.md](03-devops-agent-roundtrip/architecture.md) |

Read the chapters in order, because each one adds to the one before it. Chapters 02 and 03 compose
the same AWS DevOps Agent in two ways:

| | Chapter 02 | Chapter 03 |
| --- | --- | --- |
| Protocol to DevOps Agent | MCP: a tool call | A2A: task delegation |
| Who owns the loop | Your orchestrator | DevOps Agent |
| Your own knowledge | Mocked logs, read by your orchestrator | A specialist agent, called by DevOps Agent |

## Chapter 01: a simple Strands harness

Chapter 01 is the smallest harness that is still a harness: one Strands agent, two tools, SigV4
authentication and a session state that you can read. Each `cli.py` run is one runtime session, and
each session gets its own microVM, so the notes that one session saves are on a disk that no other
session can read. There is no Amazon Cognito: you call the agent with your own AWS credentials.

![One prompt, round trip: cli.py signs with SigV4, IAM checks InvokeAgentRuntime, the AgentCore Runtime microVM runs agent.py and the Strands agent, which calls Claude Sonnet 5 on Amazon Bedrock, and the reply streams back. Session lifecycle: active, idle, stopped, next invoke](01-simple-strands-harness/images/prompt-flow.png)

[architecture.md](01-simple-strands-harness/architecture.md) explains what a harness is, what Strands
gives you, how the harness runs on AgentCore Runtime, and why it sits behind an AWS API.

```bash
cd 01-simple-strands-harness
uv sync
uv run deploy.py         # deploy the SimpleStrandsHarness stack, about a minute
uv run test.py           # check the loop, the tools, the session disk and the history
uv run cli.py            # chat, then /history, /state, or exit
npx aws-cdk destroy      # remove the stack
```

`/history` prints the message history that the runtime holds for the session, with every tool call
and result. `/state` adds the tool list, the loop cycle count, the token count and the notes on the
session disk. Your terminal keeps no copy; both commands read the runtime.

Every deploy also prints two commands, `InvokeCommand` (AWS CLI 2.31 or later) and
`InvokeCommandBoto3`, with the runtime ARN filled in. Paste either one to see the runtime answer
without `cli.py`. To print them again, read the stack outputs:

```bash
aws cloudformation describe-stacks --stack-name SimpleStrandsHarness \
  --query 'Stacks[0].Outputs[*].[OutputKey,OutputValue]' --output text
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

![One question, one graph run: cli.py invokes the AgentCore Runtime with SigV4. In the microVM the orchestrator, Claude Sonnet 5, reads mocked logs through logs_mcp.py and calls the AWS DevOps Agent over remote MCP. A proposed fix goes to security_review, Claude Opus 5.5, which can reject once. decide() picks the decision and final_response() streams back](02-devops-harness/images/graph.png)

[architecture.md](02-devops-harness/architecture.md) explains the graph, the SigV4 identities and the
IAM grants, and walks through the code. The private logs are mocked in `logs_mcp.py`, so no extra AWS
service is deployed for them.

To run the chapter, point it at an Agent Space. Copy `devops.env.example` to `devops.env`, which is
not committed, and set `AGENT_SPACE_ID` to the id or the name of the Agent Space. To list them, run
`aws devops-agent list-agent-spaces --region us-east-1`. If the Agent Space is not in `us-east-1`, also
set `DEVOPS_AGENT_REGION`.

If you have no Agent Space, create chapter 03's first. This deploys only the Agent Space and its two
roles, in `us-east-1`, and prints its `AgentSpaceId`. Chapter 03 reuses the same stack later, so
chapter 02's investigations can then call chapter 03's specialist too.

```bash
(cd 03-devops-agent-roundtrip && uv sync && npx aws-cdk deploy COP404-AgentSpace)
```

```bash
cd 02-devops-harness
cp devops.env.example devops.env    # then set AGENT_SPACE_ID
uv sync
uv run deploy.py                    # deploy the DevOpsHarness stack
uv run cli.py                       # type a question at the > prompt, /state, or exit
npx aws-cdk destroy                 # remove the stack
```

The Agent Space id is part of the deployed runtime and its IAM grant, so after you change
`devops.env`, run `uv run deploy.py` again. `cli.py` prints each graph step, each tool call and the
decision, then the final answer:

```text
[orchestrator]
  -> devops_investigate
  -> logs_recent_errors
  -> devops_get_task
  -> devops_list_journal_records
[security_review]

[decision] apply_with_conditions
```

A DevOps Agent investigation takes 5 to 8 minutes, so one question takes about 10 minutes.

To run the graph without a deploy, start `uv run agent.py` and post to it on port 8080. It needs your
AWS credentials and, for the DevOps Agent, the Agent Space id (not its name) in `AGENT_SPACE_ID`:

```bash
curl -s localhost:8080/invocations -d '{"prompt": "Checkout customers are seeing errors. Why?"}'
```

## Chapter 03: the DevOps Agent round trip

Chapter 03 runs A2A in both directions. Chapter 02 calls the DevOps Agent over MCP, and its
orchestrator keeps the reasoning loop. Chapter 03 hands the loop over:

1. Your incident orchestrator (`orchestrator.py`) hands the DevOps Agent the whole investigation
   over A2A, then follows up on one chat thread about the findings.
2. During the investigation, the DevOps Agent calls a specialist agent that you deployed on
   AgentCore Runtime and registered with the Agent Space. The specialist knows what no AWS API
   knows: owners, on-call, promotion order, change freezes and the rollback rule.

![One round trip, A2A both ways: orchestrator.py gets the DevOps Agent card and sends message:send with tenant investigation. AWS DevOps Agent owns the loop, reads your AWS account through the Agent Space role, and calls the registered specialist on AgentCore Runtime over A2A, signed as bedrock-agentcore. The specialist returns the owner, the freeze and the approver, and the task completes with the answer](03-devops-agent-roundtrip/images/roundtrip.png)

[architecture.md](03-devops-agent-roundtrip/architecture.md) explains MCP versus A2A, each request in
the round trip, the IAM roles, the known limits and the details that fail at runtime.

The chapter deploys two stacks: `COP404-AgentSpace`, an Agent Space with the two IAM roles it needs,
and `COP404-Specialist`, the specialist's runtime and the role DevOps Agent assumes to call it. If you
created `COP404-AgentSpace` for chapter 02, `deploy.py` reuses it, and chapter 02's investigations
call the specialist as well.

```bash
cd 03-devops-agent-roundtrip
uv sync
uv run deploy.py           # deploy both stacks, then write roundtrip.env
source roundtrip.env
uv run register.py         # once: register the specialist with the Agent Space
uv run test.py             # four checks: space, runtime, card, registration
uv run cli.py --chat       # a quick check: DevOps Agent answers at once and calls the specialist
uv run orchestrator.py     # the round trip, 10 to 15 minutes
npx aws-cdk destroy --all  # remove both stacks; remove chapter 02 first if it uses this Agent Space
```

Run `register.py` only once. A second run registers a second remote agent, which DevOps Agent then
lists twice. If `test.py` already reports a registered remote agent, skip it. Run it again only when
the runtime ARN, the invoke role or the signing service changes.

`orchestrator.py` takes these flags:

- `--step` waits for Enter before each turn to DevOps Agent, at a terminal only.
- `--investigation <id>` skips turn 1 and starts the follow-ups about an investigation that already
  finished.
- `--thread <id>` sends the follow-ups on a chat you started in the operator web app (the id is in
  its URL, `/chat/<id>`). The web app lists only chats that you started there, so this puts the
  conversation on screen.

To have every chat the orchestrator starts show in your web app chat list, deploy with
`uv run deploy.py --chat-as <your role ARN>`. That role may then assume the Agent Space's operator
role, and `roundtrip.env` gets `OPERATOR_ROLE_ARN`.

`uv run cli.py` sends the question straight to DevOps Agent, with no orchestrator. To see the call to
the specialist, list the journal of the investigation with
`aws devops-agent list-journal-records --agent-space-id $AGENT_SPACE_ID`; it is a `tool_use` block that
names `deployment_topology_agent`.

To give DevOps Agent real evidence, deploy the demo workload, `COP404-DemoWorkload`: a
`checkout-service` on ECS in `prod-us-east-1`, broken on purpose. Run the three deploys in this order,
because CloudFormation waits for the ECS service to be stable.
[stacks/demo_workload.py](03-devops-agent-roundtrip/stacks/demo_workload.py) explains each step.
`--all` does not include this stack, so it has its own destroy.

```bash
cd 03-devops-agent-roundtrip
npx aws-cdk deploy COP404-DemoWorkload -c demo-workload=true -c pool-size=50 -c health-path=/
npx aws-cdk deploy COP404-DemoWorkload -c demo-workload=true -c health-path=/
npx aws-cdk deploy COP404-DemoWorkload -c demo-workload=true
npx aws-cdk destroy COP404-DemoWorkload -c demo-workload=true   # when you finish
```

## Clean up

Each chapter deploys its own stacks, so you can run one chapter without the others. Remove a stack
when you finish with it, because a deployed runtime keeps its IAM role and logs. Run each chapter's
destroy command from its folder, and remove chapter 02 before chapter 03's `COP404-AgentSpace` if
chapter 02 uses it.

## Security

See [CONTRIBUTING](CONTRIBUTING.md#security-issue-notifications) for more information.

## License

This library is licensed under the MIT-0 License. See the LICENSE file.
