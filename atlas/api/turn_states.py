"""A chat's turn state (`contracts.turns`), built from what the engine knows of it: the run going
in this process and whether the user's Stop was taken, its newest task as stored (its status and
what it waits on, `store.waits`), and the held actions' approval cards waiting in the chat. Nothing
of it is stored; a live chat's `TurnTeller` sends it whenever it changes
(docs/adr/2026-11-10-the-engine-sends-each-chats-turn-state.md)."""

import asyncio
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass

from atlas.api import chat_approvals
from atlas.api.contracts.turns import (
    Turn,
    TurnEnding,
    TurnHeld,
    TurnIdle,
    TurnStatePayload,
    TurnStopping,
    TurnWait,
    TurnWaiting,
    TurnWorking,
)
from atlas.harness import run_admission
from atlas.store import sessions, tasks, waits
from atlas.store.lifecycles import TASKS, TaskStatus

# How long a client keeps a turn at work without hearing of it again: Grok Bot's 90 seconds
# (`node-agent-coordinator`'s default `stale_after_ms`).
FRESH_FOR = 90.0
# How often the engine says again that a turn is at work, well inside `FRESH_FOR`.
SAY_AGAIN_EVERY = 30.0

# What each wait on the user waits for, by the task's wait; any other wait on the user is a card's
# decision (an approval card, a stuck card's fix).
_WAITS_FOR: dict[waits.Wait, TurnWait] = {
    waits.ANSWER: "answer",
    waits.RECONCILIATION: "check",
    waits.SIGN_IN: "hand_back",
    waits.BLOCKED: "hand_back",
    waits.LOGIN_CARD: "sign_in",
    waits.CONNECT: "sign_in",
}

# How the turn ended, by each status of the tasks' `finished` group.
_ENDINGS: dict[TaskStatus, TurnEnding] = {
    "completed": "answered",
    "stopped": "stopped",
    "failed": "failed",
}


@dataclass(frozen=True)
class TurnFacts:
    """What the store says of a chat's newest turn."""

    # Its task: the chat's newest that no other task delegated; None before its first message.
    task: tasks.Task | None
    # A held action's approval card raised in this turn waits for the user's decision: a run
    # going is held on it.
    card_waits: bool = False
    # One raised before this turn still waits: deciding one of several cards wakes Atlas in a new
    # turn while the others wait. A run going works beside it; between runs the turn waits on it.
    earlier_card_waits: bool = False
    # Forget everything holds the queued task back.
    held_back: bool = False
    # Every helper of it still going waits on the user's Hand back: nothing of Atlas runs, as
    # Grok Bot's app doesn't count a chat awaiting the user as running (renderer
    # `index.eager-app-Cji2jV06.js` @3748813), so the chat offers no Stop there.
    helpers_held: bool = False


# A chat's facts by its session id; None for a session that is no chat (Compose, a page ask).
type FactsOf = Callable[[str], TurnFacts | None]


def facts_by(database: sqlite3.Connection) -> FactsOf:
    """The facts of a chat's newest turn, read from `database`."""

    def facts(session_id: str) -> TurnFacts | None:
        found = sessions.find_session(database, session_id)
        if found is None or found.source != "chat":
            return None
        task = tasks.latest_top_level(database, session_id)
        if task is None:
            return TurnFacts(None)
        raised = [card.created_at for card in chat_approvals.waiting_in_chat(database, session_id)]
        return TurnFacts(
            task,
            card_waits=any(at >= task.created_at for at in raised),
            earlier_card_waits=any(at < task.created_at for at in raised),
            held_back=run_admission.held(task),
            helpers_held=_helpers_held(database, task),
        )

    return facts


def _helpers_held(database: sqlite3.Connection, task: tasks.Task) -> bool:
    """Whether `task` waits on its helpers and every one of them still going waits on the user's
    Hand back."""
    if task.status != "waiting" or task.wait_reason != waits.CHILDREN:
        return False
    going = [
        (each.status, each.wait_reason)
        for each in tasks.with_subagents(database, task.id)
        if each.id != task.id and each.status in TASKS.group("unfinished") and not each.superseded
    ]
    waiting_on_them = ("waiting", waits.CHILDREN)
    return any(waits.on_hand_back(*each) for each in going) and all(
        waits.on_hand_back(*each) or each == waiting_on_them for each in going
    )


def built(
    session_id: str,
    facts: TurnFacts,
    *,
    running: bool,
    stop_asked: bool = False,
    permission_waits: bool = False,
    now: float,
) -> TurnStatePayload:
    """The chat's turn state at `now`: from its run while one goes in this process (`running`;
    `stop_asked` once the user's Stop was taken, `permission_waits` while a step waits on the
    user's permission on a Mac), else from its task as stored."""
    task = facts.task
    return TurnStatePayload(
        session_id=session_id,
        turn_id=task.id if task else None,
        turn=_live(facts, stop_asked, permission_waits) if running else _stored(facts),
        built_at=now,
        fresh_for=FRESH_FOR,
    )


def at_work(turn: Turn) -> bool:
    """Whether the turn is Atlas at work, which a client keeps only while it hears of it again."""
    return turn.state in ("working", "stopping")


def _live(facts: TurnFacts, stop_asked: bool, permission_waits: bool) -> Turn:
    if stop_asked or (facts.task is not None and facts.task.stop_requested):
        return TurnStopping(state="stopping")
    if facts.card_waits or permission_waits:
        return TurnWaiting(state="waiting", on="card")
    return TurnWorking(state="working")


def _stored(facts: TurnFacts) -> Turn:
    """Between runs: what the task waits on when it waits on anything but Atlas's own work (a
    question the run asked stands over its cards, as `task_endings.finished` has it), else a held
    action's card still waiting in the chat, whichever turn raised it (a turn that answered and
    left its card for the user's yes), else how the task stands."""
    task = facts.task
    if task is None or task.superseded:
        return TurnIdle(state="idle", ended=None)
    finished = task.status in TASKS.group("finished")
    if task.stop_requested and not finished:
        return TurnStopping(state="stopping")
    if task.status == "waiting" and waits.meaning(task.wait_reason) != "working":
        return _waiting(task.wait_reason)
    if facts.helpers_held:
        return TurnWaiting(state="waiting", on="hand_back")
    if facts.card_waits or facts.earlier_card_waits:
        return TurnWaiting(state="waiting", on="card")
    if finished:
        return TurnIdle(state="idle", ended=_ENDINGS[task.status])
    return TurnHeld(state="held") if facts.held_back else TurnWorking(state="working")


def _waiting(wait: str | None) -> Turn:
    """A task waiting on the user or held, as what it waits on means for the user
    (`waits.WAIT_MEANINGS`); a wait the table doesn't know is held, so Stop still ends it."""
    match waits.meaning(wait):
        case "approval" | "question" | "stuck":
            on = _WAITS_FOR.get(wait, "card") if waits.declared(wait) else "card"
            return TurnWaiting(state="waiting", on=on)
        case "held" | "working" | None:
            return TurnHeld(state="held")


@dataclass(frozen=True)
class LiveRun:
    """What the live session knows of the chat's run in this process."""

    running: bool
    # The user's Stop was taken and the run hasn't ended.
    stop_asked: bool = False
    # A step waits on the user's permission on a Mac (its card).
    permission_waits: bool = False


class TurnTeller:
    """Tells the clients following a live chat its turn state: each time `tell` finds it changed
    (always when `fresh`, as after a client attaches), and again every `SAY_AGAIN_EVERY` seconds
    while it is at work and someone follows it, so their copy stays fresh. A session that is no
    chat (`facts` None) is told nothing."""

    def __init__(
        self,
        session_id: str,
        facts: FactsOf,
        *,
        live: Callable[[], LiveRun],
        send: Callable[[TurnStatePayload], None],
        followed: Callable[[], bool],
        now: Callable[[], float],
    ) -> None:
        self._session_id = session_id
        self._facts = facts
        self._live = live
        self._send = send
        self._followed = followed
        self._now = now
        self._said: tuple[str | None, Turn] | None = None
        self._again: asyncio.TimerHandle | None = None

    def tell(self, *, fresh: bool = False) -> None:
        facts = self._facts(self._session_id)
        if facts is None:
            return
        live = self._live()
        state = built(
            self._session_id,
            facts,
            running=live.running,
            stop_asked=live.stop_asked,
            permission_waits=live.permission_waits,
            now=self._now(),
        )
        said = (state.turn_id, state.turn)
        if said == self._said and not fresh:
            return
        self._said = said
        if self._followed():
            self._send(state)
        self._say_again_later(state.turn)

    def close(self) -> None:
        if self._again is not None:
            self._again.cancel()
            self._again = None

    def _say_again_later(self, turn: Turn) -> None:
        self.close()
        if not at_work(turn) or not self._followed():
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return  # off the loop: the next tell on it says it again
        # real clock: a keepalive, whose freshness the desktop counts in real time
        self._again = loop.call_later(SAY_AGAIN_EVERY, lambda: self.tell(fresh=True))
