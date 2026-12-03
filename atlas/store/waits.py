"""Every wait a task can wait on (`tasks.wait_reason`), declared once: a closed set, each wait with
its kind (on the user, on a limit, on Atlas's own work) and what it means for the user, and the
named groups readers ask instead of listing waits. A limit stays a wait: it resumes by itself, or
on the user's Try again, never as a failure.
What each wait means is the one table the
engine and the desktop read (generated into `desktop/src/contract/generated.ts` as
`WAIT_MEANINGS`): Atlas still at work, held by something the user already has in front of them, or
needing them as an approval card's yes, a question card's answer or a stuck card's fix. Only the
last three notify (`notifications`) or make work need the user.

A new wait is added to `WAITS` and written through a writer typed `Wait`; the column has no CHECK,
since older releases wrote waits no longer written (`try_again`, before it was spelt as its fix),
so `tests/store/test_waits.py` holds every wait the code writes to the declaration instead
(.scratch/state-machines/issues/16-wake-ups-and-waits.md)."""

from collections.abc import Collection
from dataclasses import dataclass
from typing import Final, Literal, TypeGuard, get_args

type WaitMeaning = Literal["working", "held", "approval", "question", "stuck"]

# Who or what the work waits on: the user (an answer, a yes, a sign-in, a Hand back, a fix), a
# limit (a budget, a busy model provider, a quota, a place in the queue), or Atlas's own work (its
# Subagents, a command, a lost place it picks up again).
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


# The waits other modules name in their code (the groups below spell each wait as its Literal);
# every wait is spelt with hyphens.
ANSWER: Final = "answer"
APPROVAL: Final = "approval"
BLOCKED: Final = "blocked"
BUDGET: Final = "budget"
CHECK_IN: Final = "check-in"
CHILDREN: Final = "children"
CONNECT: Final = "connect"
LOGIN_CARD: Final = "login-card"
LOST_ACCESS: Final = "lost-access"
QUOTA: Final = "quota"
RECONCILIATION: Final = "reconciliation"
SIGN_IN: Final = "sign-in"
TRY_AGAIN: Final = "try-again"

WAITS: dict[Wait, Declared] = {
    # Atlas at work: its helpers, a command.
    "children": Declared("own_work", "working"),
    "command": Declared("own_work", "working"),
    # A background command it started still has news for it (`background_commands`).
    "background-command": Declared("own_work", "working"),
    # A coding job it launched is still working, or has ended untold (`coding_jobs`).
    "coding-job": Declared("own_work", "working"),
    # A busy provider or a free place in the queue, a routine's quiet retry of a source that
    # didn't answer: each passes by itself.
    "capacity": Declared("limit", "working"),
    "provider": Declared("limit", "working"),
    "routine-retry": Declared("limit", "working"),
    # Lost its place (a checkpoint it couldn't save): Atlas picks it up again itself (`resumes`).
    "checkpoint": Declared("own_work", "working"),
    # A campaign Atlas runs, waiting for its Atlas mailboxes to get ready.
    "mailboxes": Declared("own_work", "working"),
    # Held: the user paused its routine, or a connection's own stuck card asks for it.
    "routine-pause": Declared("user", "held"),
    "lost-access": Declared("user", "held"),
    # Held: the model can't be called for anyone, which the health line says once (`model_holds`).
    "model": Declared("limit", "held"),
    # Held: the user's own Claude or ChatGPT plan is at its usage limit; the work tries again once
    # it resets (`task_progress.wait_for_plan`), which the run's own line says.
    "plan-limit": Declared("limit", "held"),
    "approval": Declared("user", "approval"),
    "answer": Declared("user", "question"),
    "reconciliation": Declared("user", "question"),
    # Stuck: its card's fix is Continue, Take over or Try again.
    "check-in": Declared("user", "stuck"),
    "sign-in": Declared("user", "stuck"),
    # A limit met: the month's cloud computer hours, an app's usage limit (a research provider's
    # units, a YouTube project's quota), the model provider staying unavailable, more than one
    # stretch can hold or take; the user's Try again carries it on.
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
    # A login card left for a site's sign-in: its Continue starts the sign-in (`login_cards`).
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


# Atlas at work, as the user sees it: its own work, or a limit that passes by itself.
AT_WORK = frozenset(of(meanings=("working",)))
# The waits that end by themselves, nobody's act needed: Atlas's own work, and a limit that passes
# by itself (a busy provider, a place in the queue, a retry, the model held for everyone).
ENDS_BY_ITSELF = frozenset(of(kinds=("own_work", "limit"), meanings=("working", "held")))
# The waits that hold work aside rather than queue it: on the user (an answer, a yes, a fix) or on
# something only the user or the outside world ends (a paused routine, a lost connection, the
# model, a limit met). Only Atlas's own work in progress, and waits this table doesn't know, take
# a place in the queue (`tasks.queued_count`). Work held so runs nothing and uses no cloud
# computer, and only what ends its wait carries it on.
SET_ASIDE = frozenset(of(meanings=("held", "approval", "question", "stuck")))
# The waits only the user's own act ends (signing in, an answer, a yes, their word on whether an
# action went), so Continue never does.
ENDED_BY_THE_REP = frozenset[Wait]({"sign-in", "answer", "approval", "reconciliation"})
# A run that ended on one of these was still the user's own turn in their chat: their answer or
# Secure Form, their Hand back, their yes on a card, or the chat's own helpers doing what the user
# asked, whose reports wake it (`tools.users_chat`;
# docs/adr/2026-11-18-the-chat-its-helpers-wake-is-still-the-users-turn.md).
STILL_THE_USERS_TURN = (ENDED_BY_THE_REP - {"reconciliation"}) | {CHILDREN}
# Work going on by itself: its helpers, or a command, report back without the user's Continue.
ON_ITS_WAY = frozenset[Wait]({"children", "command"})
# Work that picks up again by itself in its chat: a busy provider's retry, a command's poll.
RESUMING = frozenset[Wait]({"provider", "command"})
# The waits an allowance used up leaves: the month's cloud computer hours, or an app's usage
# limit (YouTube's quota, a research app's units). Keep going carries the work and its helpers on.
ALLOWANCES = frozenset[Wait]({"budget", "quota"})
# A wait the task already had stands over how its run ended (`task_endings`): a limit met, a
# Check-in, a lost place, a step to reconcile, the model held, a routine's retry, mailboxes
# getting ready.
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
# What a waiting task may wait on and still take the user's next message (`task_admission`); the
# model held among them, as the user's next message tries it again.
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
# Work already waiting on these stays as it is when its routine's pause fences its family
# (`task_suspension.suspend_family`): a paused routine's work stops needing the user, its cards'
# yes included, but for a sign-in, an answer, their word on whether an action went, and work an
# allowance already paused. An allowance used up leaves all of `SET_ASIDE` as it is.
KEPT_BY_A_ROUTINE_PAUSE = frozenset[Wait]({"sign-in", "answer", "reconciliation", *ALLOWANCES})
# The waits a run stops its batch of calls at, the rest not run (`harness.loop`).
STOPS_A_RUNS_CALLS = frozenset[Wait]({"reconciliation", "stalled", "routine-retry"})
# A Compose press answers Atlas's question, or carries on after its Check-in (`compose`).
A_PRESS_CARRIES_ON = frozenset[Wait]({"answer", "check-in"})
# A chat's question still stands while its turn waits on nothing, its Subagents or its cards
# (`chat_questions`).
LEAVES_A_QUESTION_STANDING = frozenset[Wait]({"children", "approval"})

# Why work paused on the user can't go on, in the words its stuck card reads; Try again carries
# each on (`tasks.finish`, `.scratch/card-system/spec.md` decision 7).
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

# What a wait that needs the user needs: an approval card's yes, a question card's answer, a stuck
# card's fix.
type Need = Literal["approval", "question", "stuck"]
_NEEDS: dict[WaitMeaning, Need] = {"approval": "approval", "question": "question", "stuck": "stuck"}

# The waits that need the user.
ON_THE_REP = frozenset(of(meanings=tuple(_NEEDS)))


def declared(wait: str | None) -> TypeGuard[Wait]:
    """Whether `wait`, as `tasks.wait_reason` holds it, is one this table declares; not one an
    older release wrote, nor no wait."""
    return wait in WAIT_MEANINGS


def meaning(wait: str | None) -> WaitMeaning | None:
    """What `wait` means for the user; None for no wait, or one this table doesn't know."""
    return WAIT_MEANINGS.get(wait or "")


def need(wait: str | None) -> Need | None:
    """What `wait` needs of the user; None while Atlas is at work or something else holds it."""
    meant = meaning(wait)
    return _NEEDS.get(meant) if meant else None


def on_hand_back(status: str, wait: str | None) -> bool:
    """Whether a task with this status and wait waits on the user's Hand back of the Screen it
    asked them to take over, which only their press ends (`held_hand_overs`)."""
    return status == "waiting" and wait == SIGN_IN
