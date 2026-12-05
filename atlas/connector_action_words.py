"""The words of a tool's row on its account's Connectors page, which each tool that works through
one of the user's connections declares where it registers (`register(row=...)`): what the row is
called and what it does there.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from atlas.tool_names import current_name

type Effect = Literal["reads", "drafts", "changes", "sends", "spends"]

type Row = tuple[str, Effect]


@dataclass(frozen=True)
class Drafts:
    """A send whose call makes a draft card first, so its row offers Drafts off: the
    account's sends then skip that card (`action_decision.sends`)."""

    card: str
    """The draft card's kind ("email.send"), whose action the account's level and Drafts off are
    kept under."""

    called: str
    """How the Task note names the account's sends whose drafts are off ("email")."""


_row_of: Callable[[str], Row | None] | None = None


def rows_from(row_of: Callable[[str], Row | None]) -> None:
    """Install the one lookup `own_action` asks for a tool's row."""
    global _row_of
    _row_of = row_of


def own_action(action: str) -> str:
    """`action` as Atlas's own action is named now: the old name of one of Atlas's tools that is
    an action here is the tool's name now; an app's own action id keeps its id."""
    if _row_of is None:
        raise RuntimeError("No tool has registered its row: import atlas.tools first.")
    now = current_name(action)
    return now if _row_of(now) is not None else action
