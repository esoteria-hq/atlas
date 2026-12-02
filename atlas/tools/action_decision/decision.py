"""What the action decision answers about one call (`Decision`), before it runs and when its card is
made. Before: it runs now, and what let it go (`RunsNow`); it waits on the card its review prepares
(`Held`). When its card is made: the card's action goes now through its receipt, and what let it go
(`GoesNow`); a blocked send asks the user in the chat instead (`AsksInChat`); a computerUse
Subagent's website send waits in its parent's chat (`WaitsInParentChat`); a Subagent's card goes
back to it as its draft (`Withheld`); Stacked execution answers for it (`Stacked`). Either: it
waits on a card, its own or one the decision made (`WaitsOnCard`); it repeats a card already made
(`Repeats`); it is refused, and why (`Refused`); or a Round's is left to its Open item's check
(`LeftToCheck`). Every answer that doesn't run says what the model is told (`output`), exactly as
the step that decided it wrote it, and names the card it takes back unseen (`withdraws`), which the
executor withdraws."""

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
    # What let it go (`reviewed_calls.LetGo`: the reviewer's ALLOW, on a rule of the user's or its
    # own, the user's Allow on this call's card, or Allow once earlier in the turn); None when
    # nothing checked it.
    let_go: LetGo | None

    @property
    def level(self) -> PermissionLevel | None:
        """The user's permission level for the account's action the call is; None for a call of
        no account's action, one that only reads, or one carrying out a card the user decided."""
        return self.context.permission_level

    @property
    def account(self) -> str | None:
        """The account the call is bound to, whose action's level was checked."""
        return self.context.action_connection_id

    @property
    def target(self) -> Targeted | None:
        """What the call's target found in that account, for its handler."""
        return self.context.target

    @property
    def evidence(self) -> JsonObject | None:
        """The live facts of what the call acts on (a page's button, an app's contract)."""
        return self.context.action_evidence


@dataclass(frozen=True)
class Held:
    """The call waits on its card, which its review prepares (`ToolContext.prepare_review`): the
    tool is held for review, or the action is on Needs approval and the tool makes no card of its
    own. `context` is the one its card is prepared in."""

    context: ToolContext


@dataclass(frozen=True)
class Withdraws:
    """A card the decision takes back before the user sees it, decided by nobody."""

    # Dismissed while still pending, letting go of what it held (a parked page, a spend request).
    card: Card
    # Forgotten instead, as if never made, so no card lists it: a repeat of a reply the user
    # dismissed or saved to Drafts (`dismissed_repeats`) or of a send Atlas already made
    # (`send_repeats`); the step that proposed it keeps what the run was told.
    unseen: bool = False


@dataclass(frozen=True)
class WaitsOnCard:
    """The call waits for the user on a card: its own proposed card, or one the decision made or
    found (an Auto Review card, the floor's, the card asking to use an app on the user's Mac)."""

    output: str
    # The card it waits on; None when the card asked earlier still waits (the Mac app's).
    card_id: str | None
    # The run ends here: the user's answer to the Mac app's card wakes it.
    ends_run: bool = False
    # The call's heading names its card; a Mac app's card asks about the app, not the call.
    takes_heading: bool = True
    # The proposed card an Auto Review card holds, which its Allow once carries out.
    holding: str | None = None


@dataclass(frozen=True)
class Repeats:
    """The effect already has a card, in its `status`, and the call makes no other: before the call,
    the task's card for this exact call (`action_reviews.repeat`); when its card is made, a send
    Atlas already made, waiting or gone in the last day (`send_repeats`, `of`), whose card the new
    one is, taken back unseen (`withdraws`). The run is told which send it repeats and whether it
    went, in words its step keeps."""

    status: str
    withdraws: Withdraws | None = None
    # The send it repeats, named to the run; None before the call.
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
    """Stacked execution's answer for the card (scoped sales preparation, an exact paid
    campaign): it goes now through Stacked's receipt, or it is refused and dismissed. The model
    reads it together with what the tool said proposing the card."""

    answer: GoesNow | Refused


# What Auto Review's check says in the call's place, before the call or as its card runs.
type Review = WaitsOnCard | AsksInChat | Withheld | LeftToCheck | Refused
# The answer before a call runs (`before_a_call.decide_call`).
type CallDecision = RunsNow | Held | Repeats | Review
# The answer when a call's card is made (`when_a_card_is_made.decide_card`).
type CardDecision = GoesNow | Review | WaitsInParentChat | Stacked | Repeats
type Decision = CallDecision | CardDecision


def _said(output: str) -> JsonObject:
    found: object = json.loads(output)
    return cast(JsonObject, found) if isinstance(found, dict) else {}
