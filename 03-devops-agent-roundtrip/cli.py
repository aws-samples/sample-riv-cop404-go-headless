"""Run the round trip: hand DevOps Agent an investigation over A2A and wait for the answer.

    uv run cli.py                 # open an investigation and poll it
    uv run cli.py --chat          # the `chat` skill, which answers at once
    uv run cli.py "your question"

Needs roundtrip.env. During the investigation DevOps Agent calls the specialist over A2A
for ownership, promotion order and change policy, so the answer carries that context.
"""

from __future__ import annotations

import os
import sys

from a2a_delegate import (
    CHAT,
    delegate,
    fetch_agent_card,
    send_message,
    _state_of,
    _task_of,
    _text_of,
)

# a2a_delegate sends the `investigation` tenant, which selects the `investigate` skill, so
# the question needs no keyword. --chat sends the `chat` tenant instead.
DEFAULT_QUESTION = (
    "Checkout customers are seeing elevated 5xx errors in "
    "prod-us-east-1. What changed, what is the cause, and what is the fix? "
    "Check the deployment topology and recent changes for checkout-service."
)


def journal_hint(agent_space_id: str) -> None:
    """Print the command that lists the journal, where the call to the specialist shows."""
    print(
        "\nTo see the hand-off, tail the journal for this execution:\n"
        f"  aws devops-agent list-journal-records --agent-space-id {agent_space_id}\n"
        "The specialist call appears as a sub-agent invocation inside the agent's own\n"
        "reasoning -- that record is the round trip.\n"
    )


def main(argv: list[str]) -> int:
    agent_space_id = os.environ.get("AGENT_SPACE_ID")
    if not agent_space_id:
        print("source roundtrip.env first (or run `uv run deploy.py`)", file=sys.stderr)
        return 1

    chat_mode = "--chat" in argv
    args = [a for a in argv if not a.startswith("--")]
    question = args[0] if args else DEFAULT_QUESTION

    if chat_mode:
        # The `chat` tenant answers in one call, with no polling.
        card = fetch_agent_card(agent_space_id)
        result = _task_of(send_message(agent_space_id, question, card, tenant=CHAT))
        print(f"\n--- {_state_of(result)} ---\n{_text_of(result)}")
    else:
        delegate(agent_space_id, question)

    journal_hint(agent_space_id)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
