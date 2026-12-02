"""What the cloud computer tells each session it works for: its updates, each stamped with the
route its browser reaches sites by now, who holds the mouse and keyboard of the task the session
is on, and the stage of the cloud computer's lifecycle, and the last of them told again whenever
one changes, so the user sees the new route within moments
(docs/adr/2026-10-24-a-mac-may-carry-its-cloud-computers-browsing.md), a Hand back made on any
device clears "You're in control" on every other, and every window sees the one machine starting,
sleeping or ready, not only the window whose work woke it. The cloud computer keeps one holder per
task (its `browsers.control`), and so does this; the lifecycle is the one place the engine keeps
the stage the machine broker last said (.scratch/state-machines/issues/14-cloud-computer-state.md).
The last update is kept for a window that opens the session again, which hears none of the
updates from before it (`told`, read by `screen.endings` and `screen.state`); whether the user
took the computer to do a step or send a card themselves, until their Hand back, is the session's
hand-over's to say (`store.screen_hand_overs`).
"""

from collections.abc import Callable
from dataclasses import replace

from atlas.computer_lifecycle import stage_of
from atlas.integrations.cloud_computer_types import (
    BrowsingRoute,
    ComputerLifecycle,
    ComputerState,
    ComputerUpdate,
    HeldBy,
    Holder,
    Listener,
)

# The states that say only whether Atlas or the user has the awake computer: told again for a new
# holder, they follow it.
_HOLDING_STATES: dict[HeldBy, ComputerState] = {"atlas": "ready", "user": "rep_has_control"}


def _never() -> bool:
    return False


class SessionUpdates:
    def __init__(self) -> None:
        self.listeners: list[Listener] = []
        self._route: BrowsingRoute = "cloud"
        self._last: dict[str, ComputerUpdate] = {}
        # The task each session's updates are about: the last one an update or a Take over named.
        self._tasks: dict[str, str | None] = {}
        # Who holds each task, as the cloud computer last said; Atlas until it says otherwise.
        self._holders: dict[str | None, Holder] = {}
        # The cloud computer's stage, as the newest word about it said: the machine broker's, or
        # ready once the cloud computer answered work.
        self._lifecycle: ComputerLifecycle = "ready"
        # Whether the user switched the Mac route on, but no Mac carries it now, so browsing falls
        # back to the cloud: the API's to say, which holds the Mac's line and the Devices.
        self.mac_away: Callable[[], bool] = _never

    @property
    def route(self) -> BrowsingRoute:
        return self._route

    def used(self, session_id: str) -> bool:
        """Whether `session_id` was told anything about the cloud computer since the engine
        started: its chat used it."""
        return session_id in self._last

    def told(self, session_id: str) -> ComputerUpdate | None:
        """What `session_id` was last told, for a window that follows it again (a reload, the chat
        opened anew), on the route, holder and stage now, without its page or task, as
        `rerouted` tells it again, so it never opens the Screen by itself; None for a chat not
        told since the engine started, whose stage would only be a guess."""
        last = self._last.get(session_id)
        if last is None:
            return None
        return replace(
            last,
            page_title=None,
            page_url=None,
            task_id=None,
            route=self._route,
            held_by=self.holder(self._tasks.get(session_id)),
            lifecycle=self._lifecycle,
        )

    def holder(self, task_id: str | None) -> HeldBy:
        """Who holds `task_id`'s mouse and keyboard, as the cloud computer last said."""
        found = self._holders.get(task_id)
        return found.held_by if found else "atlas"

    def tell(
        self, session_id: str, update: ComputerUpdate, *, learnt: Holder | None = None
    ) -> None:
        """Tell `session_id` `update`, the newest word about the cloud computer, on the route
        now and with the holder of its task (the update's, else the one the session is on):
        `learnt`, when the update's maker just asked the cloud computer; Atlas, for a page Atlas
        is using, which the cloud computer answers only while Atlas holds it; else as the cloud
        computer last said. Its stage (the machine broker's, or ready for work the cloud computer
        answered) is the lifecycle from now: a new one reaches every other session told before,
        as its state unless it is ready, when each hears its own again."""
        if update.task_id is not None:
            self._tasks[session_id] = update.task_id
        task_id = self._tasks.get(session_id)
        if learnt is not None:
            self._learn(task_id, learnt)
        elif update.page_url and (kept := self._holders.get(task_id)) is not None:
            self._learn(task_id, Holder("atlas", kept.epoch))
        moved = self._keep_stage(update)
        self._send(session_id, update)
        if moved:
            self._stage_changed(update, besides=session_id)

    def heard(self, update: ComputerUpdate) -> None:
        """The machine broker said the cloud computer's stage itself, no session's work asking
        (its idle sleep, a stop at the month's hours; `MachineWake.follow`): the lifecycle from
        now, and a new one reaches every session told before, as a wake's does."""
        if self._keep_stage(update):
            self._stage_changed(update)

    def _keep_stage(self, update: ComputerUpdate) -> bool:
        """`update`'s stage (ready for one naming none) is the lifecycle from now; whether it
        moved."""
        was = self._lifecycle
        self._lifecycle = stage_of(update.state) or "ready"
        return self._lifecycle != was

    def _stage_changed(self, update: ComputerUpdate, *, besides: str | None = None) -> None:
        """Every session told before but `besides` hears the new stage `update` said, as its
        state unless it is ready, when each hears its own again."""
        for other in [each for each in self._last if each != besides]:
            stage = (
                ComputerUpdate(_HOLDING_STATES[self.holder(self._tasks.get(other))])
                if self._lifecycle == "ready"
                else ComputerUpdate(self._lifecycle, reason=update.reason)
            )
            self._send(other, stage)

    def _send(self, session_id: str, update: ComputerUpdate) -> None:
        """`update` to `session_id`'s listeners, stamped with the route, its task's holder and the
        lifecycle now, and kept as its last."""
        update = replace(
            update,
            route=self._route,
            held_by=self.holder(self._tasks.get(session_id)),
            lifecycle=self._lifecycle,
        )
        self._last[session_id] = update
        for listener in self.listeners:
            listener(session_id, update)

    def control_moved(self, session_id: str | None, task_id: str | None, now: Holder) -> None:
        """A Take over or Hand back of `task_id` went through, the cloud computer answering who
        holds it `now`: the session watching (`session_id`) hears it, on that task from now on,
        and so does every other session on the task."""
        self._learn(task_id, now)
        if session_id is not None:
            self._tasks[session_id] = task_id
            self.tell(session_id, ComputerUpdate(_HOLDING_STATES[self.holder(task_id)]))
        self._holder_changed(task_id)

    def holder_learnt(self, session_id: str | None, task_id: str | None, learnt: Holder) -> None:
        """The cloud computer says who holds `task_id` (`learnt`: its `/screen/control`, or the
        answer of a call that gave the task to the user itself). `session_id`, which asked, is on
        that task unless an update named another; each session on the task that was told
        otherwise hears its last update again with the new holder, without its page or task,
        which haven't changed."""
        self._learn(task_id, learnt)
        if session_id is not None:
            self._tasks.setdefault(session_id, task_id)
        self._holder_changed(task_id)

    def rerouted(self, route: BrowsingRoute) -> None:
        """The browser reaches sites by `route` now: each session told before hears its last
        update again on it, without its page or task, which haven't changed."""
        if route == self._route:
            return
        self._route = route
        for session_id, last in list(self._last.items()):
            self._send(session_id, replace(last, page_title=None, page_url=None, task_id=None))

    def forgotten(self, task_id: str) -> None:
        """`task_id` was deleted on the cloud computer, and what it kept of it, its holder among
        it: Atlas holds it from now, and each session on it told otherwise hears that."""
        self._holders.pop(task_id, None)
        self._holder_changed(task_id)

    def _holder_changed(self, task_id: str | None) -> None:
        """Each session on `task_id` that was told another holder hears its last update again
        with the one now, without its page or task; sessions on other tasks hear nothing."""
        held_by = self.holder(task_id)
        for session_id, on in list(self._tasks.items()):
            last = self._last.get(session_id)
            if on != task_id or (last.held_by if last else "atlas") == held_by:
                continue
            last = last or ComputerUpdate(
                _HOLDING_STATES[held_by] if self._lifecycle == "ready" else self._lifecycle
            )
            holding = last.state in _HOLDING_STATES.values()
            self._send(
                session_id,
                replace(
                    last,
                    state=_HOLDING_STATES[held_by] if holding else last.state,
                    page_title=None,
                    page_url=None,
                    task_id=None,
                ),
            )

    def _learn(self, task_id: str | None, learnt: Holder) -> None:
        """Keep `learnt` as `task_id`'s holder, unless the cloud computer said a newer one."""
        kept = self._holders.get(task_id)
        if kept is None or learnt.epoch >= kept.epoch:
            self._holders[task_id] = learnt
