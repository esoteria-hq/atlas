"""Active foreground full-desktop control leases tracked by the engine per root task and device."""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime


class LeaseConflict(Exception):
    """Another foreground screen-control lease is already active on this computer."""


@dataclass
class ActiveScreenLease:
    """One approved foreground screen-control lease held by a chat task on a Device."""

    lease_id: str
    task_id: str
    device_id: str
    device_name: str
    platform: str
    started_at: float
    expires_at: float
    suspended_by: set[str] = field(default_factory=set[str])
    aborted: bool = False
    abort_reason: str | None = None
    ended: bool = False
    last_observation_id: str | None = None
    last_observation_at: float | None = None

    @property
    def suspended(self) -> bool:
        return bool(self.suspended_by)


@dataclass(frozen=True)
class StartScreenLease:
    """Parameters for recording an approved foreground screen-control lease."""

    lease_id: str
    task_id: str
    device_id: str
    device_name: str
    platform: str
    ttl_seconds: int


class ScreenLeases:
    """Tracks active, suspended, and aborted foreground screen-control leases."""

    def __init__(self, clock: Callable[[], datetime]) -> None:
        self._clock = clock
        self._by_id: dict[str, ActiveScreenLease] = {}
        self._by_task: dict[str, ActiveScreenLease] = {}
        self._aborted_tasks: dict[str, str] = {}
        self._abort_listeners: list[Callable[[ActiveScreenLease], None]] = []

    def start(self, request: StartScreenLease) -> ActiveScreenLease:
        """Record an approved foreground lease started on `request.device_id`."""
        now = self._clock().timestamp()
        self._expire_stale(now)
        for existing in self._by_id.values():
            if existing.device_id == request.device_id and self._is_live(existing, now):
                if existing.task_id != request.task_id:
                    raise LeaseConflict(
                        f"{request.device_name} already has an active full-screen control session."
                    )
                existing.ended = True
        lease = ActiveScreenLease(
            lease_id=request.lease_id,
            task_id=request.task_id,
            device_id=request.device_id,
            device_name=request.device_name,
            platform=request.platform,
            started_at=now,
            expires_at=now + request.ttl_seconds,
        )
        self._aborted_tasks.pop(request.task_id, None)
        self._by_id[request.lease_id] = lease
        self._by_task[request.task_id] = lease
        return lease

    def active_for_task(self, task_id: str) -> ActiveScreenLease | None:
        """The live (non-aborted, non-ended, non-expired) lease for `task_id`, if any."""
        now = self._clock().timestamp()
        self._expire_stale(now)
        lease = self._by_task.get(task_id)
        if lease is None or not self._is_live(lease, now):
            return None
        return lease

    def by_id(self, lease_id: str) -> ActiveScreenLease | None:
        now = self._clock().timestamp()
        self._expire_stale(now)
        return self._by_id.get(lease_id)

    def aborted_reason(self, task_id: str) -> str | None:
        """Why `task_id`'s screen lease was aborted, or None if it was not aborted."""
        self._expire_stale(self._clock().timestamp())
        return self._aborted_tasks.get(task_id)

    def record_observation(self, task_id: str, lease_id: str, observation_id: str) -> None:
        """Record the latest full-screen screenshot `observation_id` on `task_id`'s active lease."""
        lease = self.active_for_task(task_id)
        if lease is None or lease.lease_id != lease_id:
            return
        lease.last_observation_id = observation_id
        lease.last_observation_at = self._clock().timestamp()

    def is_observation_fresh(
        self, task_id: str, lease_id: str, observation_id: str, *, max_age_s: float = 120.0
    ) -> bool:
        """Whether `observation_id` is the latest screenshot observation on this lease and fresh."""
        lease = self.active_for_task(task_id)
        if lease is None or lease.lease_id != lease_id:
            return False
        if lease.last_observation_id != observation_id or lease.last_observation_at is None:
            return False
        return (self._clock().timestamp() - lease.last_observation_at) <= max_age_s

    def suspend_for_card(self, task_id: str, card_id: str) -> ActiveScreenLease | None:
        """Suspend `task_id`'s active lease while `card_id` waits for the user.

        Returns the lease only on the transition from active to suspended so the caller sends one
        `screen.lease_suspend` ask.
        """
        lease = self.active_for_task(task_id)
        if lease is None:
            return None
        was_suspended = lease.suspended
        lease.suspended_by.add(card_id)
        return None if was_suspended else lease

    def resume_after_card(self, task_id: str, card_id: str) -> ActiveScreenLease | None:
        """Clear `card_id` from the lease's wait set.

        Returns the lease when no waiting cards remain and the lease is still valid (not aborted,
        ended, or expired), so the caller sends `screen.lease_resume`.
        """
        lease = self._by_task.get(task_id)
        if lease is None or card_id not in lease.suspended_by:
            return None
        lease.suspended_by.discard(card_id)
        now = self._clock().timestamp()
        self._expire_stale(now)
        if lease.suspended or not self._is_live(lease, now):
            return None
        return lease

    def mark_aborted(self, device_id: str, lease_id: str, reason: str) -> ActiveScreenLease | None:
        """Immediately revoke `lease_id` on `device_id` after a device abort notification."""
        lease = self._by_id.get(lease_id)
        if lease is None or lease.device_id != device_id:
            return None
        if lease.aborted:
            return lease
        lease.aborted = True
        lease.abort_reason = reason
        lease.suspended_by.clear()
        self._aborted_tasks[lease.task_id] = reason
        for listener in list(self._abort_listeners):
            listener(lease)
        return lease

    def device_lost(self, device_id: str, *, reason: str = "disconnect") -> list[ActiveScreenLease]:
        """Revoke every active lease on `device_id` when it disconnects or switches off."""
        aborted: list[ActiveScreenLease] = []
        now = self._clock().timestamp()
        for lease in list(self._by_id.values()):
            if lease.device_id == device_id and self._is_live(lease, now):
                done = self.mark_aborted(device_id, lease.lease_id, reason)
                if done is not None:
                    aborted.append(done)
        return aborted

    def end_for_task(self, task_id: str) -> ActiveScreenLease | None:
        """End `task_id`'s active lease cleanly."""
        lease = self.active_for_task(task_id)
        if lease is None:
            return None
        lease.ended = True
        lease.suspended_by.clear()
        return lease

    def on_abort(self, listener: Callable[[ActiveScreenLease], None]) -> Callable[[], None]:
        """Subscribe to lease abort events; returns an unsubscribe callback."""
        self._abort_listeners.append(listener)

        def remove() -> None:
            if listener in self._abort_listeners:
                self._abort_listeners.remove(listener)

        return remove

    def _is_live(self, lease: ActiveScreenLease, now: float) -> bool:
        return not lease.aborted and not lease.ended and now < lease.expires_at

    def _expire_stale(self, now: float) -> None:
        for lease in list(self._by_id.values()):
            if not lease.aborted and not lease.ended and now >= lease.expires_at:
                lease.aborted = True
                lease.abort_reason = "expired"
                lease.suspended_by.clear()
                self._aborted_tasks[lease.task_id] = "expired"
                for listener in list(self._abort_listeners):
                    listener(lease)
