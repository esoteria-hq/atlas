"""Which of an account's actions a tool call is (`ConnectorAction`, `CallAction`), and what a tool
declares to find it (`AccountTarget`, `register(target=...)`): the types the registry and the
targets (`call_targets`) share, kept apart from the user's connections, which the registry never
imports."""

from __future__ import annotations

from collections.abc import Awaitable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from atlas.connector_action_words import Effect

if TYPE_CHECKING:
    # The context imports the registry, which imports this module for its declarations.
    from atlas.tools.tool_context import JsonObject, Targeted, ToolContext


@dataclass(frozen=True)
class ConnectorAction:
    # The tool's name, or the app's or MCP server's own action id.
    id: str
    label: str
    effect: Effect
    # Drafts off applies: Gmail's and Outlook's Send email, Slack's Send messages.
    makes_drafts: bool = False
    # The app's or server's own words for it; empty for Atlas's tools.
    about: str = ""
    # Every call proposes a card the floor keeps, whatever the level (`Effects.always_asks`).
    always_asks: bool = False

    @property
    def leveled(self) -> bool:
        """Whether its level applies: an action that only reads, or keeps a draft nobody else
        sees, never waits for review, so its row has only its toggle."""
        return self.effect not in ("reads", "drafts")

    @property
    def offers_level(self) -> bool:
        """Whether its row offers a level: not one whose level never applies (`leveled`), nor
        one that always asks, whose card the floor keeps at every level. The permission gate reads
        `leveled`; the Connectors page and `permission_levels.set` read this."""
        return self.leveled and not self.always_asks


@dataclass(frozen=True)
class CallAction:
    """The account and action a tool call is, with what its target found for the handler once the
    gate binds the call to this account (`kept`)."""

    connection_id: str
    action: ConnectorAction
    kept: Targeted | None = None


class AccountTarget(Protocol):
    """How a call of a tool finds the accounts it acts through (`register(target=...)`): each
    with the account's action the call is (every candidate of a read), or why the call can't run,
    in the tool's own words. Empty for a call that is no account's action, or one whose handler
    says itself why it can't run."""

    def calls(
        self, name: str, args: JsonObject, context: ToolContext
    ) -> Awaitable[list[CallAction] | str]: ...
