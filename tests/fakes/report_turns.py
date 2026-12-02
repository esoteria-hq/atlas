"""Catching a test that waits for a report turn only a slow Subagent brings.

A Subagent that ends before its parent's next model call is told in that call, as news on a tool
result (`conversation_notes`), and wakes no report turn. When a report turn tells of a Subagent
whose replies the test had all let go before the parent's call before it, the turn came only
because this run's Subagent was slow, and a test waiting for it stalls in the runs where it isn't.
The fake model's `Watch` names such a run; this module numbers that run's `message.complete` as
its session sends it, and `Rpc.events_until_complete` fails a test that waits for it, as
`Hold.wait_reached` does at a hold in the turn's reply, saying how to hold the Subagent's answer
instead. It fails in the runs where the race went the test's way too, so a new test with the
mistake fails on its first run."""

import threading
from collections.abc import Callable
from typing import Protocol

import pytest

from atlas.api.contracts.events import MessageCompletePayload
from atlas.api.live_sessions import LiveSession
from atlas.store import runs
from atlas.store.sessions import model_task_context
from tests.fakes.holds import Hold

_lock = threading.Lock()
# Why each lucky report turn's run must not be waited for, by run id.
_runs: dict[str, str] = {}
# Its completion, published and not yet numbered (by the payload's id), then numbered.
_unnumbered: dict[int, str] = {}
_completions: dict[tuple[str, int], str] = {}


def lucky(run_id: str, why: str) -> None:
    """Name the run of a report turn that came only because a Subagent ended late."""
    with _lock:
        _runs[run_id] = why


def why_not_wait(session_id: str, seq: int) -> str | None:
    """Why the test must not wait for the session's event `seq`: the completion of a lucky
    report turn; None for any other event."""
    with _lock:
        return _completions.get((session_id, seq))


def watch(monkeypatch: pytest.MonkeyPatch) -> None:
    """Number each lucky report turn's completion as its session sends it."""
    publish: Callable[[LiveSession, object], None] = LiveSession.publish  # pyright: ignore[reportAssignmentType] - called as given
    send: Callable[[LiveSession, object], None] = LiveSession._send  # pyright: ignore[reportPrivateUsage, reportAssignmentType] - the one step that numbers an event

    def published(session: LiveSession, payload: object) -> None:
        run = runs.current.get()
        if isinstance(payload, MessageCompletePayload) and run is not None:
            with _lock:
                if run.id in _runs:
                    _unnumbered[id(payload)] = _runs[run.id]
        publish(session, payload)

    def sent(session: LiveSession, payload: object) -> None:
        with _lock:
            if (why := _unnumbered.pop(id(payload), None)) is not None:
                seq = session._latest_seq + 1  # pyright: ignore[reportPrivateUsage] - the number `_send` gives it
                _completions[(session.id, seq)] = why
        send(session, payload)

    monkeypatch.setattr(LiveSession, "publish", published)
    monkeypatch.setattr(LiveSession, "_send", sent)


def forget() -> None:
    """Forget every lucky turn, so the next test in the worker starts with none."""
    with _lock:
        _runs.clear()
        _unnumbered.clear()
        _completions.clear()


class Reply(Protocol):
    """A scripted reply, as the fake model serves it."""

    @property
    def scripted_at(self) -> float: ...

    def holds(self) -> list[Hold]: ...


class Watch:
    """Each Subagent's replies and each task's model calls, as the fake model serves them."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._replies: dict[str, list[Reply]] = {}
        self._last_call: dict[str, float] = {}
        # The last reply of each Subagent already checked against a report turn.
        self._checked: dict[str, Reply] = {}

    def served(self, reply: Reply | None, arrived: float) -> None:
        """Note the reply a run's call that `arrived` then is served, and name its run when it is
        a report turn's reply telling of a Subagent the test had let go before the call before."""
        running, task_id = runs.current.get(), model_task_context.get()
        if running is None or task_id is None:
            return
        database = running.database
        row = database.execute(
            "SELECT parent_id, reporting FROM tasks WHERE id=?", (task_id,)
        ).fetchone()
        if row is None:
            return
        with self._lock:
            if row[0] is not None and reply is not None:
                self._replies.setdefault(task_id, []).append(reply)
            before, self._last_call[task_id] = self._last_call.get(task_id), arrived
        if not row[1] or reply is None or before is None:
            return
        children = database.execute(
            "SELECT id, instruction FROM tasks WHERE parent_id=? AND reported=1", (task_id,)
        ).fetchall()
        with self._lock:
            for child_id, job in children:
                replies = self._replies.get(child_id)
                if not replies or self._checked.get(child_id) is replies[-1]:
                    continue
                self._checked[child_id] = replies[-1]
                # A hold in any of its replies kept it from ending until released.
                if max(_free_at(each) for each in replies) < before:
                    why = _lucky(job)
                    lucky(running.id, why)
                    for hold in reply.holds():
                        hold.unowed = why


def _free_at(reply: Reply) -> float:
    """When nothing the test holds stood between a request and this reply's end: when it was
    scripted, or when its last hold was released (never, while one still holds)."""
    released = [hold.released_at for hold in reply.holds()]
    if None in released:
        return float("inf")
    return max([reply.scripted_at, *(at for at in released if at is not None)])


def _lucky(job: str) -> str:
    return (
        f"This waits for the report turn of the Subagent assigned {job[:80]!r}, which came only "
        "because the Subagent happened to end after its parent's next model call: its scripted "
        "answer was free before that call, and a Subagent that ends first is told in that call "
        "instead, with no report turn, so this wait stalls in the runs where it does. Hold the "
        "Subagent's answer until Atlas's turn has ended: `hold = Hold()`, "
        "`fake_openai.reply(hold, ..., when=<the Subagent>)`, and `hold.release()` after "
        "`rpc.submit` returns, before waiting for the report "
        "(`tests/api/test_ws_subagent_assignment.py`)."
    )
