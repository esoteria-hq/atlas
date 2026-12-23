"""Every wait a task can wait on (`tasks.wait_reason`), declared once."""

from collections.abc import Collection
from dataclasses import dataclass
from typing import Final, Literal, TypeGuard, get_args

type WaitMeaning = Literal["working", "held", "approval", "question", "stuck"]

type WaitKind = Literal["user", "limit", "own_work"]

type Wait = Literal[
    "children",
    "command",
    "background-command",
    "coding-job",
    "capacity",
    "provider",
    "routine-retry",
    "checkpoint",
    "mailboxes",
    "routine-pause",
    "lost-access",
    "model",
    "plan-limit",
    "approval",
    "answer",
    "reconciliation",
    "check-in",
    "sign-in",
    "budget",
    "quota",
    "stalled",
    "provider-exhausted",
    "context",
    "iterations",
    "resolved",
    "blocked",
    "connect",
    "try-again",
    "login-card",
]


@dataclass(frozen=True)
class Declared:
    kind: WaitKind
    meaning: WaitMeaning


ANSWER: Final = "answer"
APPROVAL: Final = "approval"
BLOCKED: Final = "blocked"
BUDGET: Final = "budget"
CHECK_IN: Final = "check-in"
CHILDREN: Final = "children"
CONNECT: Final = "connect"
LOGIN_CARD: Final = "login-card"
LOST_ACCESS: Final = "lost-access"
PLAN_LIMIT: Final = "plan-limit"
QUOTA: Final = "quota"
RECONCILIATION: Final = "reconciliation"
SIGN_IN: Final = "sign-in"
TRY_AGAIN: Final = "try-again"

WAITS: dict[Wait, Declared] = {
    "children": Declared("own_work", "working"),
    "command": Declared("own_work", "working"),
    # A background command it started still has news for it.
    "background-command": Declared("own_work", "working"),
    # A coding job it launched is still working, or has ended untold.
    "coding-job": Declared("own_work", "working"),
    # A busy provider, a place in the queue, a routine's quiet retry: each passes by itself.
    "capacity": Declared("limit", "working"),
    "provider": Declared("limit", "working"),
    "routine-retry": Declared("limit", "working"),
    # Lost its place: Atlas picks it up again itself.
    "checkpoint": Declared("own_work", "working"),
    # A campaign waiting for its Atlas mailboxes to get ready.
    "mailboxes": Declared("own_work", "working"),
    # Held: the user paused its routine, or a connection's own stuck card asks for it.
    "routine-pause": Declared("user", "held"),
    "lost-access": Declared("user", "held"),
    # Held: the model can't be called for anyone.
    "model": Declared("limit", "held"),
    # Held: the user's own Claude or ChatGPT plan is at its limit; it tries again on reset.
    "plan-limit": Declared("limit", "held"),
    "approval": Declared("user", "approval"),
    "answer": Declared("user", "question"),
    "reconciliation": Declared("user", "question"),
    # Stuck: its card's fix is Continue, Take over or Try again.
    "check-in": Declared("user", "stuck"),
    "sign-in": Declared("user", "stuck"),
    # A limit met (cloud hours, an app's quota, the provider down); Try again carries it on.
    "budget": Declared("limit", "stuck"),
    "quota": Declared("limit", "stuck"),
    "stalled": Declared("user", "stuck"),
    "provider-exhausted": Declared("limit", "stuck"),
    "context": Declared("limit", "stuck"),
    "iterations": Declared("limit", "stuck"),
    "resolved": Declared("user", "stuck"),
    "blocked": Declared("user", "stuck"),
    "connect": Declared("user", "stuck"),
    "try-again": Declared("user", "stuck"),
    # A login card for a site's sign-in: its Continue starts the sign-in.
    "login-card": Declared("user", "stuck"),
}

WAIT_MEANINGS: dict[str, WaitMeaning] = {wait: each.meaning for wait, each in WAITS.items()}

_KINDS: tuple[WaitKind, ...] = get_args(WaitKind.__value__)
_MEANINGS: tuple[WaitMeaning, ...] = get_args(WaitMeaning.__value__)


def of(
    *,
    kinds: Collection[WaitKind] = _KINDS,
    meanings: Collection[WaitMeaning] = _MEANINGS,
    besides: Collection[Wait] = (),
) -> tuple[Wait, ...]:
    """The declared waits of these kinds that mean one of these, but `besides`, in their order."""
    return tuple(
        wait
        for wait, each in WAITS.items()
        if each.kind in kinds and each.meaning in meanings and wait not in besides
    )


# Atlas at work as the user sees it: its own work, or a limit that passes by itself.
AT_WORK = frozenset(of(meanings=("working",)))
# The waits that end with nobody's act: Atlas's own work, or a limit that passes.
ENDS_BY_ITSELF = frozenset(of(kinds=("own_work", "limit"), meanings=("working", "held")))
# The waits that hold work aside rather than queue it; only what ends one carries it on.
SET_ASIDE = frozenset(of(meanings=("held", "approval", "question", "stuck")))
# The waits only the user's own act ends, so Continue never does.
ENDED_BY_THE_REP = frozenset[Wait]({"sign-in", "answer", "approval", "reconciliation"})
# Helpers waking a chat: docs/adr/2026-11-18-the-chat-its-helpers-wake-is-still-the-users-turn.md
STILL_THE_USERS_TURN = (ENDED_BY_THE_REP - {"reconciliation"}) | {CHILDREN}
# Work whose helpers or command report back without the user's Continue.
ON_ITS_WAY = frozenset[Wait]({"children", "command"})
# Work that picks up again by itself in its chat.
RESUMING = frozenset[Wait]({"provider", "command"})
# An allowance used up (cloud computer hours, an app's quota); Keep going carries it on.
ALLOWANCES = frozenset[Wait]({"budget", "quota"})
# A wait the task already had stands over how its run ended.
KEPT_OVER_A_RUN_END = frozenset[Wait](
    {
        "budget",
        "quota",
        "check-in",
        "iterations",
        "reconciliation",
        "context",
        "checkpoint",
        "stalled",
        "provider-exhausted",
        "model",
        "routine-retry",
        "mailboxes",
    }
)
# A task waiting on one of these still takes the user's next message.
TAKES_A_MESSAGE = frozenset[Wait](
    {
        "answer",
        "approval",
        "check-in",
        "children",
        "background-command",
        "coding-job",
        "context",
        "checkpoint",
        "stalled",
        "provider",
        "provider-exhausted",
        "model",
        "plan-limit",
        "mailboxes",
        "sign-in",
    }
)
# Work waiting on these stays as it is when its routine's pause fences its family.
KEPT_BY_A_ROUTINE_PAUSE = frozenset[Wait]({"sign-in", "answer", "reconciliation", *ALLOWANCES})
# A run stops its batch of calls at these, the rest not run.
STOPS_A_RUNS_CALLS = frozenset[Wait]({"reconciliation", "stalled", "routine-retry"})
# A Compose press answers Atlas's question, or carries on after its Check-in.
A_PRESS_CARRIES_ON = frozenset[Wait]({"answer", "check-in"})
# A chat's question still stands while its turn waits on these.
LEAVES_A_QUESTION_STANDING = frozenset[Wait]({"children", "approval"})

# Why work paused on the user can't go on, in its stuck card's words.
PAUSED_ON_THE_REP: dict[Wait, str] = {
    "provider-exhausted": "The AI service Atlas uses stayed unavailable, so this work paused.",
    "stalled": "Atlas kept repeating a step here without getting anywhere, so it paused.",
    "context": "This work grew too long for Atlas to hold at once, so it paused.",
    "iterations": "Atlas took as many steps on this as one stretch of work allows.",
    "check-in": (
        "Atlas has been working on this a long while since you last said anything. Try again"
        " tells it to keep going."
    ),
    "budget": "This month's cloud computer hours are used up, so it paused.",
    "quota": "An app this work uses has reached its usage limit for now, so it paused.",
}

# What a wait needs of the user: a card's yes, a question's answer, a stuck card's fix.
type Need = Literal["approval", "question", "stuck"]
_NEEDS: dict[WaitMeaning, Need] = {"approval": "approval", "question": "question", "stuck": "stuck"}

# The waits that need the user.
ON_THE_REP = frozenset(of(meanings=tuple(_NEEDS)))


def declared(wait: str | None) -> TypeGuard[Wait]:
    """Whether `wait` is one this table declares; not one an older release wrote, nor no wait."""
    return wait in WAIT_MEANINGS


def meaning(wait: str | None) -> WaitMeaning | None:
    """What `wait` means for the user; None for no wait, or one this table doesn't know."""
    return WAIT_MEANINGS.get(wait or "")


def need(wait: str | None) -> Need | None:
    """What `wait` needs of the user; None while Atlas is at work or something else holds it."""
    meant = meaning(wait)
    return _NEEDS.get(meant) if meant else None


def on_hand_back(status: str, wait: str | None) -> bool:
    """Whether a task with this status and wait waits on the user's Hand back, which only their
    press ends."""
    return status == "waiting" and wait == SIGN_IN
