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
| [02 · DevOps harness](02-devops-harness/)                 | An orchestrator that combines private logs, the AWS DevOps Agent over A2A, and a security reviewer |
| [05 · Software factory](05-software-factory/)             | Six agents turn one product goal into tested code and a release, and you approve each step |

## Chapter 05: the software factory

Chapter 05 turns one product goal into tested code and a release. An example goal is "a task
tracker MVP with projects, tasks, workflow, assignment and a summary". Six agents run in turn on
AgentCore Runtime: clarify, plan, build, test, review, and release. The factory stops for you three
times. You answer its questions, you approve the feature list, and you approve the release. After
the review, it downloads the code to your laptop as a zip and shows the code in the terminal.
Every stage writes an OpenTelemetry audit trail to CloudWatch, and every call is signed with SigV4.

To learn the chapter, read these files in order:

1. [architecture.md](05-software-factory/architecture.md) explains what happens when you run the
   factory and what each component does. It also walks through the code.
2. [README.md](05-software-factory/README.md) explains how to run the factory, where the code
   goes, the settings, and the known limits.
3. The docstring at the top of [evals.py](05-software-factory/evals.py) explains how the agents
   are graded.

To run the chapter, use these commands:

```bash
cd 05-software-factory
uv sync
uv run deploy.py                           # deploy the SoftwareFactory stack
uv run cli.py "your product goal here"     # answer the questions, approve, get the code
uv run test.py --yes                       # the full cycle on a built-in goal, then the checks
uv run evals.py                            # grade the agents, about two minutes
npx aws-cdk destroy                        # remove the stack
```

A goal with five features takes about 15 to 30 minutes.

## How to run any chapter

```bash
cd 01-simple-strands-harness
npx aws-cdk bootstrap    # once per account and Region
uv run deploy.py         # builds, deploys, and names the next step
uv run test.py           # prints the deployed resources and checks them
uv run cli.py            # chat, then /history, /state, or exit
npx aws-cdk destroy      # remove the chapter
```

Chapter 05 uses the same commands, but its `cli.py` takes a product goal. See the section above.

## Prerequisites

You need these items for every chapter:

1. [uv](https://docs.astral.sh/uv/) and Node.js for `npx`.
2. AWS credentials and a Region in your environment or `~/.aws`. A chapter deploys to whichever
   account and Region those credentials point to.
3. Amazon Bedrock model access in that Region. Chapter 01 uses Claude Sonnet 5 through the
   `us.anthropic.claude-sonnet-5` inference profile, and so does chapter 05. The Region must be a
   US Region.

## Security

See [CONTRIBUTING](CONTRIBUTING.md#security-issue-notifications) for more information.

## License

This library is licensed under the MIT-0 License. See the LICENSE file.
