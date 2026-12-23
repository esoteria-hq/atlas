"""Device lease lifecycle hooks driven by approval cards opening, settling, or tasks stopping."""

import logging
import sqlite3

from atlas.devices.devices import Devices, NotAnswered
from atlas.devices.devices import Refused as DeviceRefused
from atlas.devices.screen_leases import ActiveScreenLease
from atlas.one_off_tasks import OneOffTasks
from atlas.store import action_reviews, tasks
from atlas.store.approvals import Card
from atlas.tools import screen_lease

logger = logging.getLogger(__name__)


class ScreenLeaseHooks:
    """Suspends an active foreground screen lease while any approval card waits, resumes it once
    settled if still valid, and ends it when its task is withdrawn."""

    def __init__(
        self, database: sqlite3.Connection, devices: Devices, one_offs: OneOffTasks
    ) -> None:
        self._database = database
        self._devices = devices
        self._one_offs = one_offs

    def card_opened(self, card: Card) -> None:
        if card.kind == screen_lease.SCREEN_CONTROL_CARD or card.status != "pending":
            return
        task = action_reviews.task_for(self._database, card.id)
        if task is None:
            return
        root = tasks.root(self._database, task)
        lease = self._devices.screen_leases.suspend_for_card(root.id, card.id)
        if lease is not None:
            self._one_offs.spawn("screen_lease", self._suspend(lease))

    def card_settled(self, card: Card) -> None:
        if card.kind == screen_lease.SCREEN_CONTROL_CARD or card.status == "pending":
            return
        task = action_reviews.task_for(self._database, card.id)
        if task is None:
            return
        root = tasks.root(self._database, task)
        lease = self._devices.screen_leases.resume_after_card(root.id, card.id)
        if lease is not None:
            self._one_offs.spawn("screen_lease", self._resume(lease))

    def turn_ended(self, session_id: str) -> None:
        """Release a press's screen before its answer. A grant or question can still be waiting."""
        # Presses on several Macs share a session, so its newest task may not be the one that ended.
        for lease in self._devices.screen_leases.live():
            task = tasks.find(self._database, lease.task_id)
            if (
                task is not None
                and task.session_id == session_id
                and task.trigger == "compose"
                and tasks.terminal(task)
                and self._devices.screen_leases.end_for_task(task.id) is not None
            ):
                self._one_offs.spawn("screen_lease", self._end(lease, "finished"))

    def task_withdrawn(self, task_id: str) -> None:
        task = tasks.find(self._database, task_id)
        if task is None:
            return
        root = tasks.root(self._database, task)
        lease = self._devices.screen_leases.end_for_task(root.id)
        if lease is not None:
            self._one_offs.spawn("screen_lease", self._end(lease, "stopped"))

    async def _suspend(self, lease: ActiveScreenLease) -> None:
        try:
            await self._devices.ask(
                screen_lease.SCREEN_CONTROL_CONNECTOR,
                "screen.lease_suspend",
                {"lease_id": lease.lease_id, "reason": "approval_card"},
                within_s=10,
                device_id=lease.device_id,
                any_switch=True,
            )
        except (DeviceRefused, NotAnswered) as error:
            logger.info("suspending screen lease %s did not complete: %s", lease.lease_id, error)

    async def _resume(self, lease: ActiveScreenLease) -> None:
        try:
            await self._devices.ask(
                screen_lease.SCREEN_CONTROL_CONNECTOR,
                "screen.lease_resume",
                {"lease_id": lease.lease_id},
                within_s=10,
                device_id=lease.device_id,
            )
        except DeviceRefused as refused:
            if refused.code in ("user_aborted", "lease_expired"):
                reason = "expired" if refused.code == "lease_expired" else "stop_button"
                self._devices.screen_leases.mark_aborted(lease.device_id, lease.lease_id, reason)
            logger.info("resuming screen lease %s was refused: %s", lease.lease_id, refused)
        except NotAnswered as error:
            logger.info("resuming screen lease %s did not complete: %s", lease.lease_id, error)

    async def _end(self, lease: ActiveScreenLease, reason: str) -> None:
        try:
            await self._devices.ask(
                screen_lease.SCREEN_CONTROL_CONNECTOR,
                "screen.lease_end",
                {"lease_id": lease.lease_id, "reason": reason},
                within_s=10,
                device_id=lease.device_id,
                any_switch=True,
            )
        except (DeviceRefused, NotAnswered) as error:
            logger.info("ending screen lease %s did not complete: %s", lease.lease_id, error)
