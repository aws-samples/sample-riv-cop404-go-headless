"""Case 2: your incident orchestrator and AWS DevOps Agent hold a conversation over A2A.

    uv run orchestrator.py                          # the default incident
    uv run orchestrator.py "your question"
    uv run orchestrator.py --investigation <id>     # skip turn 1, chat about a finished one
    uv run orchestrator.py --step                   # at a terminal, Enter before each turn
    uv run orchestrator.py --thread <id>            # follow up on a chat you started in the web app

delegate_investigation hands DevOps Agent the whole question. It runs its own loop, and
partway through it calls our specialist (case 3) for what AWS cannot know. Then
ask_devops_agent follows up on the chat tenant, in one thread, about those findings. Your own tools (paging, the
ticket, the fix as a pull request) would go next to these two.

Needs roundtrip.env, and Amazon Bedrock access to the model below.
"""

from __future__ import annotations

import os
import sys

import httpx
from strands import Agent, tool

from a2a_delegate import (OPERATOR_ROLE_ARN, TERMINAL_STATES, _state_of, _text_of, chat, delegate,
                          thread_record)

MODEL = "us.anthropic.claude-sonnet-5"
AGENT_SPACE_ID = os.environ.get("AGENT_SPACE_ID")

DEFAULT_QUESTION = (
    "Checkout customers are seeing elevated 5xx errors in prod-us-east-1. "
    "Find the cause and tell me what to do next."
)

INSTRUCTIONS = """\
You are the incident orchestrator for the checkout team. You run the response; you do not
investigate AWS yourself. You talk to DevOps Agent, in this order:
1. Call delegate_investigation once, with the whole question and what the user told you.
2. With ask_devops_agent, name the investigation by its id and ask which fix the change
   freeze allows and who must approve it. Then, on the same thread_id, ask it to draft a short
   status update. If a reply ends in a question or an offer, answer it on the same thread_id.
3. Then write the response: the cause, the fix, who must approve it, and who to page.
Keep what DevOps Agent said about owners, freezes and policy; do not invent any."""

# --step: wait for Enter before each DevOps Agent turn, so a presenter can talk over it.
STEP = False
# --thread: a chat thread opened in the operator web app. The app lists only chats that you
# started there, so following up on yours puts the conversation on screen.
THREAD = None
SENT: list[str] = []
# The thread this run is on. If the model omits thread_id on a later turn, the turn still
# goes to this thread instead of opening a second one.
_thread: str | None = None


def _pause() -> None:
    """With --step at a terminal, wait for Enter. Without a terminal, carry on."""
    if STEP and sys.stdin.isatty():
        input("  [Enter to send]")


@tool
def delegate_investigation(question: str) -> str:
    """Hand AWS DevOps Agent the whole investigation over A2A and return its answer.
    Args:
        question: the full question, with every detail the user gave.
    """
    print(f"\n[turn 1] you \u2192 DevOps Agent (investigation)\n{question}\n")
    _pause()
    result = delegate(AGENT_SPACE_ID, question)
    text = _text_of(result) or "DevOps Agent returned no text."
    state = _state_of(result)
    if state not in TERMINAL_STATES:
        # Still running: say so, so the model does not open a second one.
        return f"Investigation {result.get('id')} is {state}; do not delegate again.\n{text}"
    return f"investigation {result.get('id')}:\n{text}"


_turn = 1


@tool
def ask_devops_agent(message: str, thread_id: str | None = None) -> str:
    """Send DevOps Agent a chat message, and return its reply with the chat thread's id.

    Args:
        message: what to say. To discuss an investigation, name it by its id.
        thread_id: the chat thread's id, from an earlier reply. Omit it to start a thread.
    """
    global _turn, _thread
    _turn += 1
    thread_id = thread_id or _thread or THREAD
    SENT.append(message)
    print(f"\n[turn {_turn}] you \u2192 DevOps Agent (chat thread {thread_id or 'new'})\n{message}")
    _pause()
    try:
        thread_id, answer = chat(AGENT_SPACE_ID, message, thread_id)
        _thread = thread_id
    except httpx.TimeoutException:
        # DevOps Agent may still finish the work; the next message on the thread gets it.
        answer = "no reply within the client timeout; ask again on the same thread"
    except RuntimeError as error:  # an HTTP error, from a2a_delegate._call
        answer = f"no reply ({str(error)[:200]}); ask again on the same thread"
    print(f"\n[DevOps Agent \u2192 you] (thread {thread_id or 'new'})\n{answer}\n")
    return f"thread {thread_id or 'new'}:\n{answer}"


def main(argv: list[str]) -> int:
    global STEP, THREAD
    STEP = "--step" in argv
    argv = [arg for arg in argv if arg != "--step"]
    if "--thread" in argv:
        at = argv.index("--thread")
        THREAD = argv[at + 1]
        del argv[at:at + 2]
    investigation = None
    if "--investigation" in argv:
        at = argv.index("--investigation")
        investigation = argv[at + 1]
        del argv[at:at + 2]
    if not AGENT_SPACE_ID:
        print("source roundtrip.env first (or run `uv run deploy.py`)", file=sys.stderr)
        return 1
    # One tool call at a time: Strands runs parallel tool calls concurrently, and two
    # follow-ups sent at once would open two chat threads instead of continuing one.
    from strands.tools.executors import SequentialToolExecutor

    orchestrator = Agent(
        name="incident_orchestrator",
        model=MODEL,
        system_prompt=INSTRUCTIONS,
        # With --investigation, turn 1 already happened: no tool to open another.
        tools=[ask_devops_agent] if investigation else [delegate_investigation, ask_devops_agent],
        tool_executor=SequentialToolExecutor(),
    )
    question = argv[0] if argv else DEFAULT_QUESTION
    if investigation:
        question += (f"\n\nDevOps Agent already finished investigation {investigation} on this. "
                     "Skip step 1 and start at step 2, naming that investigation by its id.")
    if THREAD and not thread_record(AGENT_SPACE_ID, THREAD)[0]:
        print(f"chat {THREAD} has no title, so the web app will not list it: send it one line "
              "in the web app first", file=sys.stderr)
        return 1
    orchestrator(question)
    print()
    _report_web_app()
    return 0


def _report_web_app() -> None:
    """Say where the conversation shows up in the operator web app, and check that it does."""
    thread = THREAD or _thread
    if not thread:
        return
    if not (THREAD or OPERATOR_ROLE_ARN):
        print("[web app] this chat belongs to the role that ran this script, so the operator "
              "web app does not list it; set OPERATOR_ROLE_ARN, or use --thread")
        return
    titled, on_thread = thread_record(AGENT_SPACE_ID, thread)
    landed = sum(message in on_thread for message in SENT)
    print(f"[web app] {landed} of {len(SENT)} turns are in chat {thread}"
          f"{'' if titled else ' (no title yet, so not listed)'}: "
          f"https://{AGENT_SPACE_ID}.aidevops.global.app.aws/chat/{thread}")


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
