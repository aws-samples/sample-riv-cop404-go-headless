# Simple Strands harness: architecture

This chapter explains two concepts, a harness and Strands, with the smallest example that has both:
one agent, two tools and state you can read, deployed on Amazon Bedrock AgentCore Runtime. Four files do
the job. `agent.py` is the harness, `deploy.py` is the AWS CDK app that ships it, `cli.py` is the client
you run in your terminal, and `test.py` checks the deployed harness.

## What a harness is

A model call takes text and returns text. A harness wraps the model in a loop with tools and state:

1. It sends the conversation and the tool list to the model.
2. If the model asks for a tool, the harness runs the tool and adds the result to the conversation.
3. It calls the model again, and repeats until the model answers without a tool call.

The harness keeps the conversation, the tool results and the counters between calls, so the next
prompt builds on everything before it. This harness can return that state: the payload
`{"command": "state"}` returns it instead of an answer, and `cli.py` prints it with `/state`. This is
two prompts in one session:

```
  model    us.anthropic.claude-sonnet-5
  tools    recall, remember
  messages 8   loop cycles 4
  tokens   2943 total (2800 in, 143 out)
  notes    Code word: harness-5c0230db
   1 user      Remember this code word: harness-5c0230db
   2 assistant thinks (kept by the model)
   2 assistant calls remember({"fact": "Code word: harness-5c0230db"})
   3 user      returns saved: Code word: harness-5c0230db
   4 assistant Got it, I've saved the code word: harness-5c0230db
   5 user      What code word did I give you? Answer with the word only.
   6 assistant thinks (kept by the model)
   6 assistant calls recall({})
   7 user      returns Code word: harness-5c0230db
   8 assistant harness-5c0230db
```

Two prompts gave eight messages and four loop cycles. For each prompt the harness called the model,
ran a tool, fed the result back, and called the model again. That loop is what a plain model call does
not have.

## What Strands gives you

[Strands Agents](https://strandsagents.com) is the harness, so `agent.py` writes no loop. It declares
the model, the instructions and the tools:

```python
@tool
def remember(fact: str) -> str:
    """Append one fact to the notes file of this session.

    Args:
        fact: The fact to keep, in one line.
    """

agent = Agent(
    model="us.anthropic.claude-sonnet-5",
    system_prompt=SYSTEM_PROMPT,
    tools=[remember, recall],
)
```

- **`@tool`** turns a Python function into a tool. Its name, docstring and type hints become the tool
  description that the model reads, so the docstring is written for the model.
- **`Agent`** runs the loop. Each model call is one cycle of its event loop, and it keeps going while
  the model asks for tools.
- **`agent.messages`** is the history: a list of typed content blocks (`text`, `reasoningContent`,
  `toolUse`, `toolResult`), not a transcript of strings. Messages 2 and 6 above each hold two blocks,
  the model's reasoning and the tool call it chose.
- **`agent.event_loop_metrics`** counts the cycles and the tokens, so the cost and depth of a session
  are measurable.
- **`agent.stream_async(prompt)`** runs the loop and yields events as they happen, including the text
  of the reply.

## Running the harness on AgentCore Runtime

![One prompt, round trip: cli.py signs with SigV4, IAM checks InvokeAgentRuntime, the AgentCore Runtime microVM runs agent.py and the Strands agent, which calls Claude Sonnet 5 on Amazon Bedrock, and the reply streams back. Session lifecycle: active, idle, stopped, next invoke](images/prompt-flow.png)

`BedrockAgentCoreApp` serves the harness on the runtime contract: `/invocations` and `/ping` on port
8080. Its `@app.entrypoint` is an async generator that yields each `data` event from
`agent.stream_async`. The SDK sends them as server-sent events, and `cli.py` prints each line as it
arrives.

Each `runtimeSessionId` gets its own microVM, so one microVM holds one `Agent` and one conversation.
The state lives in three places:

| State | Where | Lifetime |
| --- | --- | --- |
| Message history | The `Agent` object in the microVM | The session |
| Notes from `remember` | A file on the microVM disk | The session, even if the context is trimmed |
| Cycle and token counters | `agent.event_loop_metrics` | The session |

Your terminal holds none of it, so `/history` works from a second terminal on the same session id. A
session stops after 15 idle minutes or 8 hours, and the microVM is wiped. For longer history, use
AgentCore Memory.

`cli.py` signs `invoke_agent_runtime` with SigV4 from your own credentials. AWS IAM is the runtime's
default inbound authentication, so there is no Amazon Cognito and no token code. The session id must be
at least 33 characters
([sessions](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-sessions.html)).

Details that fail at runtime:

- `app.run(host="0.0.0.0")`, because the SDK otherwise binds `127.0.0.1`, which the runtime cannot
  reach.
- The code is mounted read-only, so `remember` writes to the temporary directory.
- `us.anthropic.claude-sonnet-5` is a cross-Region inference profile, so the execution role allows the
  profile and the foundation model in every US Region it routes to. One Region ARN fails with
  `AccessDeniedException` in the others.

## How the code reaches the runtime

![One command, npx aws-cdk deploy: agent.py and deploy.py stage() build .build/ with arm64 wheels, CDK uploads the asset zip to S3, CloudFormation creates the SimpleStrandsHarness stack with an IAM execution role and the AgentCore Runtime](images/deploy-flow.png)

`cdk.json` runs `uv run deploy.py`, so `deploy.py` is both the build script and the CDK app. Its
`stage()` function installs the locked dependencies into `.build/` as Linux arm64 wheels for Python
3.12, the AgentCore Python runtime, then copies `agent.py` next to them. CDK uploads the folder as a code
zip, so no Docker is needed. A change to `agent.py` updates the same runtime in place, and the runtime
ARN stays the same.

## Rationale: why not a coding CLI on a remote box

A coding CLI such as Kiro CLI or Claude Code is the better tool when a person does the work. It already
has a shell, file tools, MCP servers and permission prompts. Build a harness like this one when the
caller is a program:

- **An AWS API, not a terminal.** Any program with an IAM role calls `InvokeAgentRuntime`, with no SSH,
  no shell and no long-lived host.
- **Isolation per session.** Each session's microVM has its own disk and is wiped when the session
  stops. One CLI host shares one file system, one process space and one credential file.
- **IAM as the security model.** Each caller signs with their own credentials, access is granted by IAM
  policy, and CloudTrail records every invoke. The agent's role allows one model and its own logs.
- **You own the loop.** You choose the tools, the prompt and the limits, so the agent is safe to expose
  to callers you do not trust.

## What `test.py` checks

`test.py` sends two prompts in one session (save a code word, then ask for it) and reads the state. It
fails unless the history has `toolUse` and `toolResult` blocks, the loop ran more cycles than there
were prompts, the code word is in the notes on the session disk, and the history holds more messages
than the prompts.

## Where to extend it

Tools go in the `Agent(tools=[...])` list in `agent.py`, and their permissions go in the
`add_to_role_policy` call in `deploy.py`. Both ship with the next `uv run deploy.py`.
