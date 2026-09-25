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

## How to run any chapter

```bash
cd 01-simple-strands-harness
npx aws-cdk bootstrap    # once per account and Region
uv run deploy.py         # builds, deploys, and names the next step
uv run test.py           # prints the deployed resources and checks them
uv run cli.py            # chat, then /history, /state, or exit
npx aws-cdk destroy      # remove the chapter
```

## Prerequisites

You need these items for every chapter:

1. [uv](https://docs.astral.sh/uv/) and Node.js for `npx`.
2. AWS credentials and a Region in your environment or `~/.aws`. A chapter deploys to whichever
   account and Region those credentials point to.
3. Amazon Bedrock model access in that Region. Chapter 01 uses Claude Sonnet 5 through the
   `us.anthropic.claude-sonnet-5` inference profile, so the Region must be a US Region.

## Security

See [CONTRIBUTING](CONTRIBUTING.md#security-issue-notifications) for more information.

## License

This library is licensed under the MIT-0 License. See the LICENSE file.
