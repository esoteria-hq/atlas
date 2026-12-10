"""What the action decision answers about one call (`Decision`), before it runs and when its card is
made."""

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import cast

from atlas.store.approvals import Card
from atlas.store.permission_levels import PermissionLevel
from atlas.store.requested_actions import Allowed
from atlas.store.reviewed_calls import LetGo
from atlas.tools.tool_context import JsonObject, Targeted, ToolContext
from atlas.tools.tool_outcome import already, already_sent, tool_error


@dataclass(frozen=True)
class RunsNow:
    """The call runs now, in `context`: bound to the account its level was found for, with what
    its target found there, the live evidence it was checked on and its scope's guard."""

    context: ToolContext
    let_go: LetGo | None

    @property
    def level(self) -> PermissionLevel | None:
        """The user's permission level for the account's action the call is; None for a call of
        no account's action, one that only reads, or one carrying out a card the user decided."""
        return self.context.action.permission_level

    @property
    def account(self) -> str | None:
        """The account the call is bound to, whose action's level was checked."""
        return self.context.action.action_connection_id

    @property
    def target(self) -> Targeted | None:
        """What the call's target found in that account, for its handler."""
        return self.context.action.target

    @property
    def evidence(self) -> JsonObject | None:
        """The live facts of what the call acts on (a page's button, an app's contract)."""
        return self.context.action.action_evidence


@dataclass(frozen=True)
class Held:
    """The call waits on its card, which its review prepares (`ToolContext.prepare_review`): the
    tool is held for review, or the action is on Needs approval and the tool makes no card of its
    own."""

    context: ToolContext


@dataclass(frozen=True)
class Withdraws:
    """A card the decision takes back before the user sees it, decided by nobody."""

    card: Card
    unseen: bool = False


@dataclass(frozen=True)
class WaitsOnCard:
    """The call waits for the user on a card: its own proposed card, or one the decision made or
    found (an Auto Review card, the floor's, the card asking to use an app on the user's Mac)."""

    output: str
    card_id: str | None
    ends_run: bool = False
    takes_heading: bool = True
    holding: str | None = None


@dataclass(frozen=True)
class Repeats:
    """The effect already has a card, in its `status`, and the call makes no other: before the call,
    the task's card for this exact call (`action_reviews.repeat`); when its card is made, a send
    Atlas already made, waiting or gone in the last day (`send_repeats`, `of`), whose card the new
    one is, taken back unseen (`withdraws`)."""

    status: str
    withdraws: Withdraws | None = None
    of: Card | None = None

    @property
    def output(self) -> str:
        if self.of is None:
            return already(self.status)
        return already_sent(self.of.id, self.of.summary, self.status)


@dataclass(frozen=True)
class Refused:
    """The call is refused, and nothing was done: `output` is the error the model reads."""

    output: str
    withdraws: Withdraws | None = None

    @classmethod
    def because(
        cls, reason: str, category: str | None = None, withdraws: Withdraws | None = None
    ) -> "Refused":
        """Refused for `reason`, in today's error `category` when it has one."""
        output = tool_error(reason, category=category) if category else tool_error(reason)
        return cls(output, withdraws)

    @property
    def reason(self) -> str:
        return str(_said(self.output).get("error", ""))

    @property
    def category(self) -> str | None:
        """What kind of refusal (`switched_off`, `denied`, `waiting`, `auto_review_blocked`, …);
        None for one with none."""
        category = _said(self.output).get("category")
        return category if isinstance(category, str) else None


@dataclass(frozen=True)
class LeftToCheck:
    """A Round's call that needs the user's approval: a Round brings no card, so nothing was done
    and the call is left to its Open item's check, which asks the user."""

    output: str
    withdraws: Withdraws | None = None


@dataclass(frozen=True)
class GoesNow:
    """The proposed card's action goes now, with no decision of the user's: the executor approves
    `card`, keeps what let it go (`allowed`) and carries it out through its receipt under
    `guard`, which stops it when the task's authority changed."""

    card: Card
    allowed: Allowed
    guard: Callable[[], None]


@dataclass(frozen=True)
class AsksInChat:
    """A send blocked for its message in the user's own chat: no card, the draft is forgotten
    unseen, and Atlas asks the user what they want (`auto_review_gate.CHAT_ASKS`)."""

    output: str


@dataclass(frozen=True)
class WaitsInParentChat:
    """A computerUse Subagent's website send the floor keeps: its card waits in the chat of
    `session_id`, its parent's, where the user is, and Approve presses it in the parent's
    browser."""

    output: str
    card: Card
    session_id: str


@dataclass(frozen=True)
class Withheld:
    """A Subagent's card that didn't go: nothing was done, and its exact draft goes back to the
    Subagent to report; Atlas puts it on a card for the user
    (docs/adr/2026-10-14-subagents-report-to-the-agent-that-assigned-them.md)."""

    output: str
    withdraws: Withdraws | None = None


@dataclass(frozen=True)
class Stacked:
    """Stacked execution's answer for the card (scoped sales preparation, an exact paid campaign):
    it goes now through Stacked's receipt, or it is refused and dismissed."""

    answer: GoesNow | Refused


type Review = WaitsOnCard | AsksInChat | Withheld | LeftToCheck | Refused
type CallDecision = RunsNow | Held | Repeats | Review
type CardDecision = GoesNow | Review | WaitsInParentChat | Stacked | Repeats
type Decision = CallDecision | CardDecision


def _said(output: str) -> JsonObject:
    found: object = json.loads(output)
    return cast(JsonObject, found) if isinstance(found, dict) else {}
