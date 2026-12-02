"""The answer a Connect card sits under: the card ends the run, so a run that ends on one whose
response had no words makes one more call, without tools, asking for it
(docs/adr/2026-10-22-a-connect-card-is-a-row-under-the-answer.md)."""

from collections.abc import Collection

from atlas.harness.prompt_text import ANSWER_BEFORE_THE_CARD

# The tools that end a run on a Connect card: AskToConnect, and a draft through an app that isn't
# connected, which ends the run only when it put the card up (`tools.missing_app`).
_CONNECT_CARD_MAKERS = frozenset({"AskToConnect", "DraftExternalMessage"})


def owed(ended_by: Collection[str], text: str, *, last_call: bool, interrupted: bool) -> bool:
    """Whether the run, which tools `ended_by` ended after a response saying `text`, makes one
    more call for its answer: never on the quantum's last call or once the user stopped or
    corrected it."""
    return (
        bool(_CONNECT_CARD_MAKERS & set(ended_by))
        and not text.strip()
        and not last_call
        and not interrupted
    )


def request(answering: bool) -> str | None:
    """The Task note's request on that call, else none."""
    return ANSWER_BEFORE_THE_CARD if answering else None
