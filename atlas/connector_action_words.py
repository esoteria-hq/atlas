"""The words of a tool's row on its account's Connectors page, which each tool that works through
one of the user's connections declares where it registers (`register(row=...)`): what the row is
called and what it does there: reads, drafts (a private draft, which nobody else sees), changes,
sends or spends; and, for a send whose call makes a draft card first, that card (`Drafts`). A
leaf beside `atlas.tool_names`, so the store reads a level kept under an old name the way the
tools name it (`own_action`), and the app a held call works in (`namespace_of`), asking the
lookups the registry installs (`rows_from`).
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from atlas.tool_names import current_name

type Effect = Literal["reads", "drafts", "changes", "sends", "spends"]

# A tool's row: its label on the page and what the action does.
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


# Each tool's row by its name now (`registry.row_of`) and its namespace (`registry.namespace_of`),
# installed as the tools register: the store imports no tool.
_row_of: Callable[[str], Row | None] | None = None
_namespace_of: Callable[[str], str | None] | None = None


def rows_from(
    row_of: Callable[[str], Row | None], namespace_of: Callable[[str], str | None]
) -> None:
    """Install the lookups `own_action` asks for a tool's row and `namespace_of` for its group."""
    global _row_of, _namespace_of
    _row_of, _namespace_of = row_of, namespace_of


def namespace_of(tool: str) -> str | None:
    """The group the tool named `tool`, now or by an old name, is listed in: an app's own tools'
    is that app's id ("notion"); None for no such tool."""
    if _namespace_of is None:
        raise RuntimeError("No tool has registered its namespace: import atlas.tools first.")
    return _namespace_of(tool)


def own_action(action: str) -> str:
    """`action` as Atlas's own action is named now: the old name of one of Atlas's tools that is
    an action here (`atlas.tool_names`) is the tool's name now. Anything else stays as it is: an
    app's or MCP server's own action id keeps its id though it shares an old tool name, as
    GitHub's `delete_file` does Atlas's old file delete's."""
    if _row_of is None:
        raise RuntimeError("No tool has registered its row: import atlas.tools first.")
    now = current_name(action)
    return now if _row_of(now) is not None else action
