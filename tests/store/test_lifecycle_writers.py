"""Seeded random sequences of the store's own writers of tasks and cards, on a migrated database.
Every row any of them adds starts where its declaration says rows start, every state they write
is a declared move (`atlas.store.lifecycles`), and each writer makes only the moves its own code
makes: the restart that settles cards cut off mid-send never touches a waiting one, though a
purchase's pending -> unknown is declared. And each keeps the promises its writers make, every
one exercised at least once in the seeded run, or the test fails naming the one never met:

A task (`atlas.store.tasks`, `atlas.store.task_states`):
- only the run that holds it (owner and epoch) ends it or gives it back (`finish`, `requeue`);
- a claim takes only free work, with a fresh epoch (`claim`), and a heartbeat never brings back
  a run whose lease ran out (`heartbeat`);
- work that ended stays ended (`finish`, `fail`, `wait_on_the_rep`;
  docs/adr/2026-11-10-every-lifecycle-is-declared-once.md) but for the writers that carry it on:
  Continue and Try again (`continue_task`), a corrected instruction (`correct`), a chat's
  refinement (`chat_questions.reopen_completed`), a failed task waiting on Try again
  (`wait_on_the_rep`), and a Stop of a turn still sending a card (`stop`);
- work the user stopped stays stopped until Continue (`finish`; the ADR above);
- queued or waiting work is held by no run, and running work by one (`queued_or_waiting`);
- ready work is what task recovery takes up (`task_recovery.take_up_ready`, which reads
  `tasks.ready`; docs/adr/2026-10-26-background-work-keeps-going-or-says-it-stopped.md);
- work waiting aside never takes a place in the queue (`queued_count`, `waits.SET_ASIDE`).

A card (`atlas.store.approvals`):
- a yes, or a Try again, takes only a card waiting for it, and a yes that names a revision takes
  only that revision (docs/adr/2026-10-26-card-decisions-bind-reviewed-content.md);
- what a card shows changes only while it waits, and its content revision moves with it;
- a waiting card holds no decision (`Card.decided_by`, `undismiss`);
- a card Atlas withdrew reads as expired or cancelled only when that withdrawal was why, never
  for one before Bring back (`undismiss`, `card_expiries`, `card_cancellations`,
  `card_outcomes.endings`);
- the model hears of each settled card once, and again only when its outcome changed
  (`take_outcomes`; the ADR above, on a later confirmed outcome) or an edit or regenerate took
  away the message that told it (`tell_again_from`)."""

import functools
import sqlite3
import uuid
from collections import Counter
from collections.abc import Callable, Iterable
from contextlib import closing
from typing import Any, ClassVar, cast

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import (
    RuleBasedStateMachine,
    initialize,
    invariant,
    rule,
    run_state_machine_as_test,
)

from atlas import config
from atlas.store import (
    approvals,
    card_cancellations,
    card_expiries,
    card_outcomes,
    chat_questions,
    connections,
    email_draft_saves,
    failed_cards,
    lost_access,
    observations,
    sessions,
    task_states,
    task_suspension,
    tasks,
    waits,
)
from atlas.store.db import connect, transaction
from atlas.store.lifecycle import Lifecycle
from atlas.store.lifecycles import APPROVALS, DECLARED, TASKS, TaskStatus
from atlas.store.waits import Wait
from tests import seeded_cases

PICK = st.integers(min_value=0, max_value=99)
OWNERS = st.sampled_from(("one", "two"))
WAITS = st.sampled_from(tuple[Wait, ...](("answer", "command", "budget", "blocked")))
LATER = st.sampled_from((1.0, 30.0, 61.0, 120.0))
# How callers end a run (`task_endings`, `event_context`, `fresh_reads`): never running.
ENDINGS = st.sampled_from(
    tuple[TaskStatus, ...](("ready", "waiting", "completed", "failed", "stopped"))
)
SEQUENCES = settings(stateful_step_count=50, max_examples=2 * settings().max_examples)

type Moves = frozenset[tuple[str, str]]


def _to(froms: Iterable[str], *tos: str) -> Moves:
    return frozenset((was, to) for was in froms for to in tos if was != to)


def writer(**drawn: st.SearchStrategy[Any]) -> Callable[[Callable[..., None]], Any]:
    """A rule whose moves are judged against its writer's own (`Writers.moves`)."""

    def wrap(body: Callable[..., None]) -> Any:
        @functools.wraps(body)
        def run(self: "Writers", **values: Any) -> None:
            self.rule = body.__name__
            body(self, **values)

        # A spread of strategies matches none of `rule`'s typed overloads.
        return cast(Any, rule)(**drawn)(run)

    return wrap


def _watch_every_lifecycle(database: sqlite3.Connection) -> None:
    """Each row added to, and each state written in, a declared lifecycle's column, kept in the
    temporary table `written` until `Writers.judged` reads it."""
    database.execute(
        "CREATE TEMP TABLE written (lifecycle INTEGER, key TEXT, added INTEGER, was TEXT, now TEXT)"
    )
    for number, each in enumerate(DECLARED):
        noted = f"INSERT INTO written VALUES ({number}, NEW.{each.key}"
        database.execute(
            f"CREATE TEMP TRIGGER added_{number} AFTER INSERT ON main.{each.table} BEGIN "
            f"{noted}, 1, NULL, NEW.{each.column}); END"
        )
        database.execute(
            f"CREATE TEMP TRIGGER moved_{number} AFTER UPDATE OF {each.column} "
            f"ON main.{each.table} BEGIN {noted}, 0, OLD.{each.column}, NEW.{each.column}); END"
        )


class Writers(RuleBasedStateMachine):
    """One sequence of writers in its own transaction, undone at its end, on the test's database;
    each starts with two rows to write. `moves` names, for each rule, the moves of `lifecycle`
    its writer makes from where it stands; `reopens`, those that carry on a row in an ended state
    (`ended`). `checked` counts each promise as it is put to the test."""

    database: ClassVar[sqlite3.Connection]
    lifecycle: ClassVar[Lifecycle[Any, Any]]
    moves: ClassVar[dict[str, Moves]]
    reopens: ClassVar[dict[str, Moves]] = {}
    ended: ClassVar[tuple[str, ...]] = ()
    promises: ClassVar[tuple[str, ...]]
    checked: ClassVar[Counter[str]]

    def __init__(self) -> None:
        super().__init__()
        self.database.execute("BEGIN")
        self.now: float = 10.0
        self.rule: str | None = None
        self.ids: list[str] = []
        self.held_ended = False
        self.session = uuid.uuid4().hex
        sessions.create_session(
            self.database, self.session, source="chat", model="gpt-6-luna", now=1
        )

    def teardown(self) -> None:
        self.database.execute("ROLLBACK")

    def kept(self, promise: str) -> None:
        assert promise in self.promises, f"{promise!r} isn't one of {self.promises}"
        self.checked[promise] += 1

    @rule(seconds=LATER)
    def time_passes(self, seconds: float) -> None:
        self.now += seconds

    @invariant()
    def judged(self) -> None:
        """Every row added starts where its declaration says, every state written is a declared
        move, and each move of `lifecycle` is one the rule's writer makes."""
        if self.held_ended and self.rule is not None and self.rule not in self.reopens:
            self.kept("ended stays ended")
        written = self.database.execute("SELECT * FROM written").fetchall()
        self.database.execute("DELETE FROM written")
        for number, key, added, was, now in written:
            each: Lifecycle[Any, Any] = DECLARED[int(number)]
            was, to = (each.unset if state is None else state for state in (was, now))
            if added:
                assert to in each.starts, f"{each.where}: {key} added {to}, where no row starts"
                continue
            assert to in each.moves[was], f"{each.where}: {key} moved {was} -> {to}, undeclared"
            self.kept("declared")
            if each is not self.lifecycle or was == to:
                continue
            if was in self.ended:
                assert (was, to) in self.reopens.get(self.rule or "", ()), (
                    f"{self.rule} moved ended work {was} -> {to}, and it carries none on"
                )
            else:
                assert (was, to) in self.moves[self.rule or "no writer"], (
                    f"{self.rule} moved {key} {was} -> {to}, a move its writer doesn't make"
                )
                self.kept("own moves")
        self.rule = None
        self.held_ended = bool(self.ended) and any(
            state in self.ended
            for (state,) in self.database.execute(
                f"SELECT {self.lifecycle.column} FROM {self.lifecycle.table} "
                f"WHERE {self.lifecycle.key} IN ({','.join('?' * len(self.ids))})",
                self.ids,
            )
        )


_UNFINISHED = TASKS.group("unfinished")


class TaskWriters(Writers):
    lifecycle = TASKS
    ended = TASKS.group("finished")
    moves = {
        # Ready work, or a run whose lease ran out; its helpers paused for an allowance carry on.
        "claim": _to(("ready", "running"), "running") | _to(("waiting",), "ready"),
        "heartbeat": frozenset(),
        "finish": _to(_UNFINISHED, "ready", "waiting", "completed", "failed", "stopped"),
        "fail": _to(_UNFINISHED, "failed"),
        "stop": _to(_UNFINISHED, "stopped"),
        "carry_on": _to(("waiting",), "ready"),
        "requeue": _to(("running",), "ready"),
        "release_owner": _to(("running",), "ready"),
        "wake": _to(("waiting",), "ready"),
        "correct": _to(_UNFINISHED, "ready"),
        "reopen": frozenset(),
        "wait_on_the_rep": _to(_UNFINISHED, "waiting"),
        "ready_again": _to(("waiting",), "ready"),
        "hold": _to(_UNFINISHED, "waiting"),
        "pause_family": _to(_UNFINISHED, "waiting"),
        "complete_blocked": _to(("waiting",), "completed"),
        "done": _to(_UNFINISHED, "completed"),
    }
    reopens = {
        "carry_on": _to(("failed", "stopped"), "ready"),
        "correct": _to(TASKS.group("finished"), "ready"),
        "reopen": _to(("completed",), "ready"),
        "wait_on_the_rep": _to(("failed",), "waiting"),
        "stop": _to(("completed",), "stopped"),
    }
    promises = (
        "declared",
        "own moves",
        "ended stays ended",
        "a lost run ends nothing",
        "a claim takes free work",
        "a heartbeat never revives a lost lease",
        "the user's Stop holds",
        "held by a run only while running",
        "ready work is taken up",
        "work aside takes no place in the queue",
    )

    def __init__(self) -> None:
        super().__init__()
        self.runs: list[tasks.Task] = []
        self.stopped: set[str] = set()
        self.events: set[str] = set()
        self.proactive = config.proactivity_settings().enabled

    def _task(self, pick: int) -> tasks.Task:
        found = tasks.find(self.database, self.ids[pick % len(self.ids)])
        assert found is not None
        return found

    @initialize()
    def two_runs(self) -> None:
        """A chat's run, and an event's whose account needs connecting again."""
        self.begin("one")
        self.begin("two")
        account = connections.save_connection(
            self.database,
            provider="google",
            address="rowan@example.com",
            name="Rowan",
            scopes=(),
            now=1,
        )
        connections.mark_needs_reconnect(self.database, account, "Sign in again.")
        change = observations.Observation("mail.changed", account.id, "message-1", "v1", 1, {})
        receipt = observations.receive(self.database, change, 1).id
        observations.admit(self.database, receipt, self.ids[1])
        self.events.add(self.ids[1])

    def begin(self, owner: str) -> None:
        message = sessions.add_message(
            self.database, self.session, sessions.Message("user", "Look"), now=self.now
        )
        task = tasks.begin(
            self.database,
            session_id=self.session,
            message_id=message,
            instruction="Look into it",
            trigger="chat",
            toolset="chat",
            owner=owner,
            now=self.now,
        )
        self.ids.append(task.id)
        self.runs.append(task)

    @writer(pick=PICK, owner=OWNERS)
    def claim(self, pick: int, owner: str) -> None:
        before = self._task(pick)
        claimed = tasks.claim(self.database, before.id, owner, now=self.now)
        if claimed is not None:
            free = before.status == "ready" or (
                before.status == "running" and before.lease_until <= self.now
            )
            assert free and not before.stop_requested, (
                f"a claim took work that wasn't free: {before}"
            )
            assert claimed.epoch > before.epoch, "a claim kept the epoch the last run held"
            self.kept("a claim takes free work")
            self.runs.append(claimed)

    @writer(owner=OWNERS, seconds=LATER)
    def heartbeat(self, owner: str, seconds: float) -> None:
        self.now += seconds
        lost = [
            task
            for task in map(self._task, range(len(self.ids)))
            if task.owner == owner and task.status == "running" and task.lease_until <= self.now
        ]
        tasks.heartbeat(self.database, owner, now=self.now, active_ids=frozenset(self.ids))
        for task in lost:
            assert self._task(self.ids.index(task.id)).lease_until == task.lease_until, (
                "a heartbeat brought back a run whose lease had run out"
            )
            self.kept("a heartbeat never revives a lost lease")

    @writer(pick=PICK, status=ENDINGS, wait=WAITS)
    def finish(self, pick: int, status: TaskStatus, wait: Wait) -> None:
        run = self.runs[pick % len(self.runs)]
        before = self._task(self.ids.index(run.id))
        ended = tasks.finish(
            self.database,
            run,
            status,
            now=self.now,
            result="Done.",
            wait_reason=wait if status == "waiting" else None,
        )
        if (before.owner, before.epoch) != (run.owner, run.epoch):
            assert not ended and self._task(self.ids.index(run.id)) == before, (
                "a run that lost its task ended it"
            )
            self.kept("a lost run ends nothing")

    @writer(pick=PICK)
    def fail(self, pick: int) -> None:
        tasks.fail(self.database, self._task(pick).id, "It broke.", now=self.now)

    @writer(pick=PICK)
    def stop(self, pick: int) -> None:
        task = self._task(pick)
        tasks.stop(self.database, task.id, now=self.now)
        if self._task(pick).status == "stopped":
            self.stopped.add(task.id)

    @writer(pick=PICK)
    def carry_on(self, pick: int) -> None:
        task = self._task(pick)
        if tasks.continue_task(self.database, task.id, now=self.now):
            self.stopped.discard(task.id)

    @writer(pick=PICK)
    def requeue(self, pick: int) -> None:
        run = self.runs[pick % len(self.runs)]
        before = self._task(self.ids.index(run.id))
        tasks.requeue(self.database, run, now=self.now)
        if (before.owner, before.epoch) != (run.owner, run.epoch):
            assert self._task(self.ids.index(run.id)) == before, "a lost run gave back its task"
            self.kept("a lost run ends nothing")

    @writer(owner=OWNERS)
    def release_owner(self, owner: str) -> None:
        tasks.release_owner(self.database, owner, now=self.now)

    @writer(pick=PICK, wait=WAITS)
    def wake(self, pick: int, wait: Wait) -> None:
        tasks.wake_waiting(self.database, [self._task(pick).id], wait, now=self.now)

    @writer(pick=PICK)
    def correct(self, pick: int) -> None:
        tasks.correct(self.database, self._task(pick).id, "Look again", now=self.now, batch=1)

    @writer(pick=PICK)
    def reopen(self, pick: int) -> None:
        chat_questions.reopen_completed(self.database, self._task(pick).id, now=self.now)

    @writer(pick=PICK, wait=WAITS, only_if_ready=st.booleans())
    def wait_on_the_rep(self, pick: int, wait: Wait, only_if_ready: bool) -> None:
        task_states.wait_on_the_rep(
            self.database, self._task(pick).id, wait, now=self.now, only_if_ready=only_if_ready
        )

    @writer(pick=PICK, wait=WAITS)
    def ready_again(self, pick: int, wait: Wait) -> None:
        task_states.ready_again(self.database, self._task(pick).id, wait, now=self.now)

    @writer(pick=PICK)
    def hold(self, pick: int) -> None:
        lost_access.hold(self.database, self._task(pick).id, self.now)

    @writer(pick=PICK, reason=st.sampled_from(("budget", "quota", "routine-pause")))
    def pause_family(self, pick: int, reason: Any) -> None:
        task_suspension.suspend_family(self.database, self._task(pick).id, reason, now=self.now)

    @writer(pick=PICK)
    def complete_blocked(self, pick: int) -> None:
        task_states.complete_blocked(self.database, self._task(pick).id, now=self.now)

    @writer(pick=PICK)
    def done(self, pick: int) -> None:
        task_states.done(self.database, self._task(pick).id, now=self.now)

    @rule()
    def count_the_queue(self) -> None:
        """What a Round, a routine or a brief asks before it starts (`queued_count`), which reads
        the settings each time: asked now and then, not after every step."""
        counted = 0
        for task in map(self._task, range(len(self.ids))):
            aside = task.status == "waiting" and task.wait_reason in waits.SET_ASIDE
            if aside:
                self.kept("work aside takes no place in the queue")
            held_off = not self.proactive and task.status == "ready" and task.id in self.events
            counted += task.status in _UNFINISHED and not aside and not held_off
        queued = tasks.queued_count(self.database)
        assert queued == counted, (
            f"the queue counts {queued} of these, not {counted}: "
            f"{list(map(self._task, range(len(self.ids))))}"
        )

    @invariant()
    def promised(self) -> None:
        queue = {task.id for task in tasks.ready(self.database, now=self.now)}
        for task in map(self._task, range(len(self.ids))):
            if task.status in TASKS.group("queued_or_waiting"):
                assert task.owner is None, f"{task.status} work is held by a run: {task}"
                self.kept("held by a run only while running")
            if task.status == "running":
                assert task.owner is not None, f"running work is held by no run: {task}"
            if task.status == "ready":
                assert task.id in queue, f"ready work task recovery won't take up: {task}"
                self.kept("ready work is taken up")
            if task.id in self.stopped:
                assert task.status == "stopped", f"the user's Stop didn't hold: {task}"
                self.kept("the user's Stop holds")


EMAIL = {"to": ["priya@acme.com"], "subject": "Contract", "body": "Thursday works."}


class CardWriters(Writers):
    lifecycle = APPROVALS
    moves = {
        "yes": _to(("pending",), "sending"),
        "try_again": _to(("failed",), "sending"),
        "no": _to(("pending",), "dismissed"),
        "withdrawn": _to(("pending",), "dismissed"),
        "bring_back": _to(("dismissed",), "pending"),
        "send_ends": _to(("sending",), "sent", "failed", "unknown"),
        "found_out": _to(("unknown",), "sent", "failed"),
        "later_outcome": frozenset(),
        "change": frozenset(),
        "save_to_drafts": _to(("pending",), "sending"),
        "drafts_answer": _to(("sending",), "pending", "dismissed", "unknown"),
        "restart": _to(("sending",), "unknown"),
        "tell_the_model": frozenset(),
        "edit_from": frozenset(),
    }
    promises = (
        "declared",
        "own moves",
        "a yes takes a waiting card",
        "a yes takes only the revision it names",
        "content changes only while it waits",
        "a waiting card holds no decision",
        "a withdrawal reads as why it was",
        "told once, again when it changed",
        "told again after an edit",
    )

    def __init__(self) -> None:
        super().__init__()
        self.seen: dict[str, approvals.Card] = {}
        self.untold: set[str] = set()
        self.told_in: dict[str, int] = {}
        self.messages: list[int] = []
        self.why: dict[str, str] = {}
        self.forgotten: set[str] = set()

    def _card(self, pick: int) -> approvals.Card:
        found = approvals.find_card(self.database, self.ids[pick % len(self.ids)])
        assert found is not None
        return found

    def _revision(self, card: approvals.Card, named: str) -> int | None:
        return {"reviewed": card.content_revision, "another": card.content_revision + 1}.get(named)

    @initialize()
    def two_cards(self) -> None:
        self.propose()
        self.propose()

    def propose(self) -> None:
        card = approvals.create_card(
            self.database,
            session_id=self.session,
            tool_call_id=f"call-{len(self.ids)}",
            connection_id=None,
            account="rowan@example.com",
            kind="email.send",
            payload=EMAIL,
            summary="Email to priya@acme.com",
            now=self.now,
        )
        self.ids.append(card.id)

    @writer(pick=PICK, named=st.sampled_from(("reviewed", "another", "none")))
    def yes(self, pick: int, named: str) -> None:
        before = self._card(pick)
        expected = self._revision(before, named)
        sending = approvals.start_sending(
            self.database, before.id, before.payload, now=self.now, by="pressed",
            expected_revision=expected,
        )  # fmt: skip
        if sending is not None:
            assert before.status == "pending", f"a yes took a card that wasn't waiting: {before}"
            self.kept("a yes takes a waiting card")
        if named == "another":
            assert sending is None and self._card(pick) == before, (
                "a yes took content other than the revision it named"
            )
            self.kept("a yes takes only the revision it names")

    @writer(pick=PICK, named=st.sampled_from(("reviewed", "another", "none")))
    def try_again(self, pick: int, named: str) -> None:
        before = self._card(pick)
        expected = self._revision(before, named)
        again = failed_cards.try_again(
            self.database, before.id, now=self.now, by="pressed", expected_revision=expected
        )
        if again is not None:
            assert before.status == "failed", f"Try again took a card that hadn't failed: {before}"
            self.kept("a yes takes a waiting card")

    @writer(pick=PICK)
    def no(self, pick: int) -> None:
        approvals.dismiss(self.database, self._card(pick).id, now=self.now, by="pressed")

    @writer(pick=PICK, why=st.sampled_from(("expired", "cancelled", "withdrawn")))
    def withdrawn(self, pick: int, why: str) -> None:
        """Atlas withdraws the card: nobody answered in time, the user's new message cancelled
        it, or it is withdrawn for no reason kept (`api.approval_cards.ApprovalDesk.dismiss`)."""
        card_id = self._card(pick).id
        with transaction(self.database):
            if approvals.dismiss(self.database, card_id, now=self.now) is None:
                return
            if why == "expired":
                card_expiries.record(self.database, card_id, now=self.now, waited=60.0)
            elif why == "cancelled":
                card_cancellations.record(self.database, card_id, now=self.now)
        self.why[card_id] = why

    @writer(pick=PICK)
    def bring_back(self, pick: int) -> None:
        card_id = self._card(pick).id
        if approvals.undismiss(self.database, card_id) is not None:
            if self.why.pop(card_id, "withdrawn") != "withdrawn":
                self.forgotten.add(card_id)
            self.told_in.pop(card_id, None)

    @writer(pick=PICK, status=st.sampled_from(("sent", "failed", "unknown")))
    def send_ends(self, pick: int, status: Any) -> None:
        approvals.finish(self.database, self._card(pick).id, status, outcome={"at": self.now})

    @writer(pick=PICK, status=st.sampled_from(("sent", "failed")))
    def found_out(self, pick: int, status: Any) -> None:
        approvals.settle_unknown(self.database, self._card(pick).id, status, said="the outbox")

    @writer(pick=PICK)
    def later_outcome(self, pick: int) -> None:
        approvals.keep_outcome(self.database, self._card(pick).id, {"receipt": self.now})

    @writer(pick=PICK, how=st.sampled_from(("in_words", "on_the_card", "undo")))
    def change(self, pick: int, how: str) -> None:
        card, shown = self._card(pick), {**EMAIL, "body": f"Friday at {self.now}."}
        if how == "in_words":
            approvals.revise(self.database, card.id, shown)
        elif how == "on_the_card":
            approvals.change_waiting(self.database, card.id, shown)
        else:
            approvals.undo_revise(self.database, card.id)

    @writer(pick=PICK)
    def save_to_drafts(self, pick: int) -> None:
        card = self._card(pick)
        email_draft_saves.claim(self.database, card, card.payload, now=self.now)

    @writer(pick=PICK, status=st.sampled_from(("pending", "dismissed", "unknown")))
    def drafts_answer(self, pick: int, status: Any) -> None:
        email_draft_saves.finish(self.database, self._card(pick).id, status, problem="Refused.")

    @writer()
    def restart(self) -> None:
        approvals.settle_interrupted(self.database, unknown={}, other="Atlas restarted.")

    @writer()
    def tell_the_model(self) -> None:
        """The user's next message, which carries every outcome the model hasn't heard."""
        with transaction(self.database):
            message = sessions.add_message(
                self.database, self.session, sessions.Message("user", "And?"), now=self.now
            )
            cards = approvals.take_outcomes(self.database, self.session, now=self.now)
            approvals.told_in(self.database, cards, message)
        told = {card.id for card in cards}
        assert told == self.untold, (
            f"told {sorted(told - self.untold)} again and left {sorted(self.untold - told)} untold"
        )
        if told:
            self.kept("told once, again when it changed")
        self.messages.append(message)
        self.told_in.update(dict.fromkeys(told, message))
        self.untold.clear()

    @writer(pick=PICK)
    def edit_from(self, pick: int) -> None:
        """The user edits or regenerates a message the model was told outcomes with, or one
        before it: what it and the messages after it told is told again."""
        if not self.messages:
            return
        message = self.messages[pick % len(self.messages)]
        approvals.tell_again_from(self.database, self.session, message)
        for card_id, told in list(self.told_in.items()):
            card = approvals.find_card(self.database, card_id)
            if told >= message and card is not None:
                del self.told_in[card_id]
                if card.status in APPROVALS.group("settled"):
                    self.untold.add(card_id)
                    self.kept("told again after an edit")

    @invariant()
    def promised(self) -> None:
        cards = list(map(self._card, range(len(self.ids))))
        endings = card_outcomes.endings(self.database, cards)
        for card in cards:
            if card.status == "pending":
                assert (card.decided_at, card.decided_by) == (None, None), (
                    f"a waiting card holds a decision: {card}"
                )
                self.kept("a waiting card holds no decision")
            saving = (card.outcome or {}).get("saving_to_drafts")
            if card.status == "dismissed" and card.decided_by is None and not saving:
                read = card_outcomes.card_outcome(card, endings.get(card.id)).state
                assert read == self.why[card.id], (
                    f"a card {self.why[card.id]} reads as {read}: {card}"
                )
                if card.id in self.forgotten:
                    self.kept("a withdrawal reads as why it was")
            last = self.seen.get(card.id)
            if last is not None:
                if card.payload != last.payload:
                    assert last.status == "pending", f"a {last.status} card's content changed"
                    assert card.content_revision > last.content_revision, (
                        "content kept its revision"
                    )
                    self.kept("content changes only while it waits")
                outcome = (card.status, card.outcome, card.problem, card.result_id)
                if outcome != (last.status, last.outcome, last.problem, last.result_id):
                    if card.status in APPROVALS.group("settled"):
                        self.untold.add(card.id)
                    else:
                        self.untold.discard(card.id)
            elif card.status in APPROVALS.group("settled"):
                self.untold.add(card.id)
            self.seen[card.id] = card


def _in_random_order(machine: type[Writers]) -> None:
    machine.checked = Counter()
    with closing(connect()) as database:
        _watch_every_lifecycle(database)
        machine.database = database
        run_state_machine_as_test(machine, settings=SEQUENCES)
    never = [promise for promise in machine.promises if not machine.checked[promise]]
    assert not never, (
        f"the seeded run never put {never} to the test: let the machine reach them, or the "
        "promise is kept by nothing"
    )


def test_the_task_writers_in_random_order_keep_their_promises() -> None:
    _in_random_order(TaskWriters)


def test_the_card_writers_in_random_order_keep_their_promises() -> None:
    _in_random_order(CardWriters)


def test_hypothesis_reads_no_local_constants() -> None:
    assert seeded_cases.SKIPS_THE_CONSTANT_SCAN, (
        "Hypothesis no longer reads local constants through providers._get_local_constants: find "
        "where it does now and turn that off in tests/seeded_cases.py, or each worker that runs a "
        "property test pays the scan again"
    )
