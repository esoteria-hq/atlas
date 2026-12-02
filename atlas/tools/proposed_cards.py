"""The card a call proposed, as a typed value dispatch reads (`Proposal`): a handler that proposes
a card for the user, or asks for a waiting draft to go on the user's typed "send it", says so here
(`proposes`) beside the result the model reads, and dispatch reads it inside the call's capture
(`capture_proposal`) to apply the action decision on that card (`actions.apply_proposed`). A call
that proposes nothing has none, whatever its result's words. Code that asks a proposing function
for a card of its own (a file's save card) captures that proposal itself, so it never becomes the
running call's. Outside a capture (a handler called directly, a card carried out) `proposes`
only gives the result back."""

from collections.abc import Generator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass


@dataclass(frozen=True)
class ProposedCard:
    """The call made this card for the user: the action decision decides it now
    (`when_a_card_is_made.decide_card`)."""

    card_id: str


@dataclass(frozen=True)
class TypedYes:
    """The call is the user's typed "send it" for this waiting draft card
    (`typed_yes.said_to_send`): the API decides it as their yes."""

    card_id: str


type Proposal = ProposedCard | TypedYes


class Captured:
    """What the call inside a capture proposed: its last proposal, or None."""

    proposal: Proposal | None = None


_current: ContextVar[Captured | None] = ContextVar("proposed_card", default=None)


@contextmanager
def capture_proposal() -> Generator[Captured]:
    """Keep what the code run inside proposes, apart from any capture around it."""
    captured = Captured()
    token = _current.set(captured)
    try:
        yield captured
    finally:
        _current.reset(token)


def proposes(proposal: Proposal, result: str) -> str:
    """`result`, unchanged: the call's result that says it proposed `proposal`, kept as the
    capture's proposal."""
    if (captured := _current.get()) is not None:
        captured.proposal = proposal
    return result
