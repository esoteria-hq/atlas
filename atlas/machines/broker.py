"""The broker's requests: root (an admin's profilectl, the builder, the server's conformance)
creates, deletes, lists and inspects machines, and puts a Locked profile's to sleep; a profile wakes
its own and nothing else."""

import asyncio
import logging
import re
import secrets
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any, Literal

from atlas import paths
from atlas.computer_lifecycle import ComputerLifecycle
from atlas.machines.fleet import Fleet, Snapshot
from atlas.machines.maintenance import maintain
from atlas.machines.probe import SERVICE_PORT, Activity, IdleControl
from atlas.machines.records import MachineRecord, Records

type Json = dict[str, Any]
type Probe = Callable[[str, str], Awaitable[Activity | None]]

logger = logging.getLogger(__name__)

# A machine nothing has used for this long is put to sleep.
IDLE_AFTER = 5 * 60.0
# How long each machine may be awake in a month, unless the settings say otherwise.
AWAKE_HOURS_A_MONTH = 200
# A machine that is on but whose service hasn't answered for this long is restarted.
SILENT_RESTART_AFTER = 5 * 60.0
# How long a machine that wouldn't answer after a fresh start is left off before a wake may try.
GAVE_UP_FOR = 30 * 60.0
# How often `watch` runs; awake time between two watches counts up to twice this.
WATCH_EVERY = 60.0
# How often an awake machine's data disk is snapshotted, unless the settings say otherwise.
SNAPSHOT_EVERY = 15 * 60.0
# How long a snapshot is kept, unless the settings say otherwise.
SNAPSHOT_KEEP = 7 * 24 * 3600.0
# How long every snapshot is kept before only one a day is; thinning stays under EBS's quota.
SNAPSHOT_KEEP_ALL = 24 * 3600.0
# At most this many completed snapshots are kept per profile, so repeated wake/sleep cycles stay
# bounded in both count and storage cost.
SNAPSHOT_MAX_COUNT = 12

_PROFILE_ONLY_WAKES = "A profile may only wake its own cloud computer."
# The requests that wait for news as long as it takes, dropped when their asker hangs up.
FOLLOWS = frozenset({"follow"})
# What a profile hears never names an admin: Atlas has none the user can turn to, so each says
# what Atlas does instead.
_NO_MACHINE = "This Atlas has no cloud computer, so it works without one."
_GONE = "Your cloud computer is gone, so Atlas works without one."
_RESTARTING = (
    "Your cloud computer stopped answering, so Atlas is restarting it. "
    "Saved files remain; anything unsaved on it may be lost."
)
_STARTING_FRESH = (
    "Your cloud computer still wasn't answering after a restart, so Atlas is starting it fresh. "
    "Saved files remain."
)
_GIVEN_UP = (
    "Your cloud computer isn't answering, even after Atlas restarted it twice. "
    "Atlas tries it again in half an hour, and works without it until then."
)


type _Healing = Literal["not yet", "restarted", "started fresh", "given up"]
_NEXT_HEALING: dict[_Healing, _Healing] = {
    "not yet": "restarted",
    "restarted": "started fresh",
    "started fresh": "given up",
}


@dataclass
class _Silence:
    since: float
    healed: _Healing = "not yet"
    gave_up_at: float = field(default=0.0)


@dataclass(frozen=True)
class Caller:
    """Who asked, as the kernel says: root (`profile` None), or a profile's own Linux user."""

    profile: str | None


class Broker:
    """Acts on `fleet` (None without AWS settings), keeping `records`; `probe` asks a machine's
    service what it is doing. A machine may be awake `awake_hours` a month."""

    def __init__(
        self,
        fleet: Fleet | None,
        records: Records,
        probe: Probe,
        *,
        clock: Callable[[], float] = time.time,
        awake_hours: int = AWAKE_HOURS_A_MONTH,
        idle_after: float = IDLE_AFTER,
        computer_hour_usd: float = 0,
        storage_month_usd: float = 0,
        server_month_usd: float = 0,
        quiesce: Callable[[str, str], Awaitable[bool]] | None = None,
        idle: IdleControl | None = None,
        snapshot_every: float = SNAPSHOT_EVERY,
        snapshot_keep: float = SNAPSHOT_KEEP,
        snapshot_keep_all: float = SNAPSHOT_KEEP_ALL,
        snapshot_max_count: int = SNAPSHOT_MAX_COUNT,
    ) -> None:
        self._snapshot_every = snapshot_every
        self._snapshot_keep = snapshot_keep
        self._snapshot_keep_all = snapshot_keep_all
        self._snapshot_max_count = snapshot_max_count
        self._snapshot_refused: dict[str, float] = {}
        self._quiesce = quiesce
        self._idle = idle
        self._locks: dict[str, asyncio.Lock] = {}
        self._silences: dict[str, _Silence] = {}
        self._ceiling_since: dict[str, float] = {}
        self._followers: dict[str, asyncio.Future[Json]] = {}
        self._decisions: dict[str, Json] = {}
        self._started = secrets.token_hex(4)
        self._count = 0
        self._fleet = fleet
        self._records = records
        self._probe = probe
        self._clock = clock
        self._awake_hours = awake_hours
        self._idle_after = idle_after
        self._computer_hour_usd = computer_hour_usd
        self._storage_month_usd = storage_month_usd
        self._server_month_usd = server_month_usd

    async def answer(self, caller: Caller, request: Json) -> Json:
        """Serialize each Profile's lifecycle decisions with idle shutdown."""
        profile = caller.profile or request.get("profile")
        if isinstance(profile, str) and request.get("op") in {
            "create",
            "delete",
            "wake",
            "sleep",
            "maintenance",
        }:
            async with self._locks.setdefault(profile, asyncio.Lock()):
                return await self._answer(caller, request)
        return await self._answer(caller, request)

    async def _answer(self, caller: Caller, request: Json) -> Json:
        op = request.get("op")
        if caller.profile is not None:
            if op not in {"wake", "usage", "status", "follow"} or "profile" in request:
                return {"error": _PROFILE_ONLY_WAKES}
            if op == "follow":
                return await self._follow(caller.profile, str(request.get("seen", "")))
            if op == "usage":
                return self._usage(caller.profile)
            if op == "status":
                self._decisions.pop(caller.profile, None)
                return await self._status(caller.profile)
            return await self._wake(caller.profile, _wake_reason(request))
        profile = request.get("profile")
        match op:
            case "maintenance" if isinstance(profile, str):
                return await self._maintain(profile, request)
            case "create" if isinstance(profile, str):
                return await self._create(profile)
            case "delete" if isinstance(profile, str):
                return await self._delete(profile)
            case "wake" if isinstance(profile, str):
                return await self._wake(profile, "an administrator")
            case "sleep" if isinstance(profile, str):
                return await self._sleep(profile)
            case "inspect" if isinstance(profile, str):
                return await self._inspect(profile)
            case "list":
                return await self._list()
            case _:
                return {"error": f"No such request: {op!r}."}

    async def _maintain(self, profile: str, request: Json) -> Json:
        if request.get("action") == "bind":
            state = self._records.maintenance(profile)
            source, candidate = state.get("source_machine_id"), state.get("candidate")
            if self._fleet is None or not source or not candidate:
                return {"error": "A staged source and replacement are required."}
            if await self._fleet.state(source) not in {"stopped", "gone"}:
                return {"error": "The old source must be observed stopped before cutover."}
            if await self._fleet.state(candidate["machine_id"]) != "running" or self._idle is None:
                return {"error": "The replacement has not reached held recovery."}
            recovery = await self._idle.recover(candidate["address"], candidate["key"])
            if (
                recovery is None
                or recovery.get("operation_id") != state["restore_plan"]["operation_id"]
                or recovery.get("phase") not in {"reconciling", "awake"}
            ):
                return {"error": "Verify the replacement's release and recovery before cutover."}
        return maintain(self._records, profile, request)

    async def _create(self, profile: str) -> Json:
        if self._fleet is None:
            return _not_set_up()
        if self._records.machine(profile) is not None:
            return {"error": f"{profile} already has a cloud computer."}
        token = self._records.allocation(profile, secrets.token_hex(16))
        machine = await self._fleet.create(profile, token=token)
        key = secrets.token_hex(32)
        self._records.add(
            profile,
            MachineRecord(
                machine.machine_id, machine.address, key, machine.hibernate, machine.image_id
            ),
        )
        self._records.observe(profile, self._clock(), True)
        if self._records.unsnapshotted_since(profile) is None:
            self._records.changed_since(profile, self._clock())
        return {"address": f"http://{machine.address}:{SERVICE_PORT}", "key": key}

    async def _delete(self, profile: str) -> Json:
        record = self._records.machine(profile)
        if record is None:
            token = self._records.pending_allocation(profile)
            if token and self._fleet is not None:
                await self._fleet.cancel_creation(profile, token)
                self._records.remove(profile)
                self._clear_profile_state(profile)
            return {"deleted": False}
        if self._fleet is None:
            return _not_set_up()
        maintenance = self._records.maintenance(profile)
        retained = set(maintenance.get("retired_machines", []))
        if maintenance.get("candidate"):
            retained.add(maintenance["candidate"]["machine_id"])
        for machine_id in retained - {record.machine_id}:
            if await self._fleet.state(machine_id) != "gone":
                return {
                    "error": "Retire the recorded migration sources/candidate "
                    "before deleting this Profile."
                }
        await self._fleet.delete(record.machine_id)
        self._records.remove(profile)
        self._clear_profile_state(profile)
        return {"deleted": True}

    def _clear_profile_state(self, profile: str) -> None:
        self._silences.pop(profile, None)
        self._ceiling_since.pop(profile, None)
        self._snapshot_refused.pop(profile, None)
        self._decisions.pop(profile, None)

    async def _sleep(self, profile: str) -> Json:
        """A Locked profile's machine stopped now, its disks kept
        (docs/adr/2026-10-17-the-gateway-checks-plans-and-a-builder-makes-profiles.md)."""
        record = self._records.machine(profile)
        if record is None:
            return {"asleep": False}
        if self._fleet is None:
            return _not_set_up()
        self._records.begin_stop(profile)
        await self._fleet.sleep(record.machine_id)
        self._records.observe(profile, self._clock(), False)
        await self._decided(profile)
        return {"asleep": True}

    async def _follow(self, profile: str, seen: str) -> Json:
        decision = self._decisions.get(profile)
        if decision is not None and decision["stamp"] != seen:
            return decision
        replaced = self._followers.pop(profile, None)
        if replaced is not None:
            replaced.cancel()
        heard: asyncio.Future[Json] = asyncio.get_running_loop().create_future()
        self._followers[profile] = heard
        try:
            return await heard
        finally:
            if self._followers.get(profile) is heard:
                del self._followers[profile]

    async def _decided(self, profile: str) -> None:
        self._count += 1
        decision = {**await self._status(profile), "stamp": f"{self._started}-{self._count}"}
        self._decisions[profile] = decision
        heard = self._followers.pop(profile, None)
        if heard is not None and not heard.done():
            heard.set_result(decision)

    async def watch(self) -> None:
        """Count awake time and put to sleep what should sleep; see the module's docstring."""
        if self._fleet is None:
            return
        now = self._clock()
        for profile in self._records.machines():
            async with self._locks.setdefault(profile, asyncio.Lock()):
                record = self._records.machine(profile)
                if record is not None and not self._records.maintenance(profile).get("held"):
                    await self._watch_profile(profile, record, now)

    async def _watch_profile(self, profile: str, record: MachineRecord, now: float) -> None:
        if self._fleet is None:
            return
        state = await self._fleet.state(record.machine_id)
        charged = state in ("running", "pending") or (
            state == "stopping" and bool(self._records.sleep_operation(profile))
        )
        self._records.observe(profile, now, charged)
        if state in {"stopped", "gone"}:
            self._records.finish_stop(profile)
        if (
            state == "stopped"
            and self._records.unsnapshotted_since(profile) is not None
            and not self._refused_lately(profile, now)
            and await self._snapshot(profile, record, now)
        ):
            self._records.snapshotted_asleep(profile)
        if state != "running":
            return
        await self._snapshot_if_due(profile, record, now)
        if self._records.stop_pending(profile) or await self._should_sleep(profile, record, now):
            self._records.begin_stop(profile, now)
            await self._stop(profile, record)
            if profile not in self._decisions:
                await self._decided(profile)

    async def _snapshot_if_due(self, profile: str, record: MachineRecord, now: float) -> None:
        since = self._records.unsnapshotted_since(profile)
        if since is None:
            self._records.changed_since(profile, now)
        elif now - since >= self._snapshot_every and not self._refused_lately(profile, now):
            await self._snapshot(profile, record, now)

    def _refused_lately(self, profile: str, now: float) -> bool:
        """AWS refused the profile's last snapshot within an interval, often as throttling."""
        refused = self._snapshot_refused.get(profile)
        return refused is not None and now - refused < self._snapshot_every

    async def _snapshot(self, profile: str, record: MachineRecord, now: float) -> bool:
        if self._fleet is None:
            return False
        try:
            await self._fleet.snapshot(profile, record.machine_id)
        except Exception:
            logger.exception("snapshotting %s's cloud computer failed", profile)
            self._snapshot_refused[profile] = now
            return False
        self._snapshot_refused.pop(profile, None)
        self._records.changed_since(profile, now)
        try:
            await self._remove_old_snapshots(profile, now)
        except Exception:
            logger.exception("removing %s's old snapshots failed", profile)
        return True

    async def _remove_old_snapshots(self, profile: str, now: float) -> None:
        if self._fleet is None:
            return
        snapshots = sorted(
            await self._fleet.snapshots_of(profile), key=lambda each: each.taken_at, reverse=True
        )
        kept = self._kept_snapshot_ids(snapshots, now)
        for each in snapshots:
            if each.state in ("completed", "error") and each.snapshot_id not in kept:
                await self._fleet.delete_snapshot(each.snapshot_id)

    def _kept_snapshot_ids(self, snapshots: list[Snapshot], now: float) -> set[str]:
        completed = [each for each in snapshots if each.state == "completed"]
        if not completed:
            return set()
        newest = completed[0].snapshot_id
        newest_of_day: dict[date, str] = {}
        for each in completed:
            newest_of_day.setdefault(_utc_day(each.taken_at), each.snapshot_id)
        daily: list[str] = []
        recent: list[str] = []
        for each in completed:
            age = now - each.taken_at
            is_daily = each.snapshot_id == newest or (
                age <= self._snapshot_keep
                and newest_of_day[_utc_day(each.taken_at)] == each.snapshot_id
            )
            if is_daily:
                daily.append(each.snapshot_id)
            elif age <= self._snapshot_keep_all:
                recent.append(each.snapshot_id)
        return set((daily + recent)[: self._snapshot_max_count])

    async def _stop(self, profile: str, record: MachineRecord) -> None:
        if self._fleet is None:
            return
        if (
            record.hibernate
            and self._records.sleep_operation(profile)
            and not self._out_of_hours(profile, self._clock())
            and self._clock() - self._records.stop_since(profile) < 120
        ):
            await self._fleet.hibernate(record.machine_id)
        else:
            await self._fleet.sleep(record.machine_id)

    async def _should_sleep(self, profile: str, record: MachineRecord, now: float) -> bool:
        if self._out_of_hours(profile, now):
            if self._records.sleep_operation(profile) and not self._records.sleep_confirmed(
                profile
            ):
                self._records.finish_recovery(profile)
            since = self._ceiling_since.setdefault(profile, now)
            if self._quiesce is None or await self._quiesce(record.address, record.key):
                return True
            return now - since >= 120
        self._ceiling_since.pop(profile, None)
        if self._records.sleep_confirmed(profile):
            return False
        activity = await self._probe(record.address, record.key)
        if activity is None:
            await self._silent(profile, record, now)
            return False
        self._silences.pop(profile, None)
        if activity.idle_for < self._idle_after or self._idle is None:
            return False
        if activity.sleeping and record.hibernate and not self._records.sleep_operation(profile):
            return False
        if record.hibernate:
            identity = self._records.sleep_operation(profile) or secrets.token_hex(16)
            self._records.prepare_hibernation(profile, identity)
            return await self._idle.prepare_hibernation(
                record.address, record.key, self._idle_after, identity
            )
        return await self._idle.prepare(record.address, record.key, self._idle_after)

    def _out_of_hours(self, profile: str, now: float) -> bool:
        return self._records.awake_seconds(profile, _month(now)) >= self._awake_hours * 3600

    def _hours_used(self) -> Json:
        reason = (
            f"The cloud computer has used its {self._awake_hours} hours for this month, so it "
            "can't wake until the month is over."
        )
        return _waking("out_of_hours", reason)

    async def _wake(self, profile: str, reason: str = "") -> Json:
        self._decisions.pop(profile, None)
        if self._records.maintenance(profile).get("held"):
            return _waking(
                "unavailable",
                "Your cloud computer is being maintained. Saved files remain protected.",
            )
        record = self._records.machine(profile)
        if record is None:
            return _waking("unavailable", _NO_MACHINE)
        if self._fleet is None:
            return _waking("unavailable", str(_not_set_up()["error"]))
        state = await self._fleet.state(record.machine_id)
        charged = state in ("running", "pending") or (
            state == "stopping" and bool(self._records.sleep_operation(profile))
        )
        self._records.observe(profile, self._clock(), charged)
        if self._out_of_hours(profile, self._clock()):
            return self._hours_used()
        silence = self._silences.get(profile)
        if silence is not None and silence.healed == "given up":
            if self._clock() - silence.gave_up_at < GAVE_UP_FOR:
                return _waking("unavailable", _GIVEN_UP)
            del self._silences[profile]
        if self._records.stop_pending(profile) and state in {"running", "pending"}:
            if state == "running":
                await self._stop(profile, record)
            return _waking("starting")
        match state:
            case "stopped":
                self._records.finish_stop(profile)
                if silence is not None:
                    silence.since = self._clock()
                await self._fleet.start(record.machine_id)
                logger.info("starting %s's cloud computer: %s", profile, reason or "a step")
                self._records.observe(profile, self._clock(), True)
                if self._records.unsnapshotted_since(profile) is None:
                    self._records.changed_since(profile, self._clock())
                return _waking("starting")
            case "pending" | "stopping":
                return _waking("starting")
            case "running":
                return await self._running(profile, record)
            case "gone":
                return _waking("unavailable", _GONE)

    async def _running(self, profile: str, record: MachineRecord) -> Json:
        activity = await self._probe(record.address, record.key)
        if activity is None:
            return await self._silent(profile, record, self._clock())
        self._silences.pop(profile, None)
        identity = self._records.sleep_operation(profile)
        ready_reason = ""
        if self._idle is not None and (identity or activity.sleeping):
            recovery = await self._idle.recover(record.address, record.key)
            if recovery is None:
                if not identity and await self._idle.resume(record.address, record.key):
                    return _waking("ready")
                return _waking(
                    "recovering",
                    "Getting your computer ready.",
                )
            if not identity and recovery.get("restore") == "cold":
                candidate = recovery.get("operation_id")
                if isinstance(candidate, str) and re.fullmatch("[a-f0-9]{32}", candidate):
                    identity = candidate
                    self._records.prepare_hibernation(profile, identity)
            if recovery.get("released") is True and not self._records.sleep_confirmed(profile):
                self._records.finish_recovery(profile)
                return _waking("ready")
            if recovery.get("operation_id") != identity:
                return _waking(
                    "unavailable",
                    "The computer could not verify its recovery, so it can't be used right now.",
                )
            if recovery.get("phase") == "failed":
                return _waking(
                    "unavailable", str(recovery.get("reason", "Recovery needs attention."))
                )
            if recovery.get("phase") != "awake":
                return {
                    "state": "updating" if recovery.get("phase") == "updating" else "recovering",
                    "reason": recovery.get("reason", ""),
                    "recovery_id": identity if recovery.get("phase") == "reconciling" else "",
                }
            ready_reason = str(recovery.get("reason", ""))
            self._records.finish_recovery(profile)
        if activity.sleeping and (
            self._idle is None or not await self._idle.resume(record.address, record.key)
        ):
            return _waking("starting")
        return _waking("ready", ready_reason)

    async def _silent(self, profile: str, record: MachineRecord, now: float) -> Json:
        silence = self._silences.setdefault(profile, _Silence(now))
        if silence.healed == "given up":
            return _waking("unavailable", _GIVEN_UP)
        if now - silence.since < SILENT_RESTART_AFTER or self._fleet is None:
            return _waking("starting")
        silence.since = now
        silence.healed = _NEXT_HEALING[silence.healed]
        if silence.healed == "restarted":
            await self._fleet.reboot(record.machine_id)
            return _waking("starting", _RESTARTING)
        self._records.begin_stop(profile, now)
        await self._fleet.sleep(record.machine_id)
        if silence.healed == "started fresh":
            return _waking("starting", _STARTING_FRESH)
        silence.gave_up_at = now
        return _waking("unavailable", _GIVEN_UP)

    async def _status(self, profile: str) -> Json:
        """The stage `profile`'s machine is at, starting nothing; with a stop under way AWS may
        still say running."""
        record = self._records.machine(profile)
        if record is None or self._fleet is None:
            return _waking("unavailable", _NO_MACHINE)
        if self._records.maintenance(profile).get("held"):
            return _waking("unavailable", "Your computer is being maintained.")
        state = await self._fleet.state(record.machine_id)
        if state == "gone":
            return _waking("unavailable", _GONE)
        if state in {"stopped", "stopping"} or self._records.stop_pending(profile):
            if self._out_of_hours(profile, self._clock()):
                return self._hours_used()
            return _waking("sleeping")
        activity = await self._probe(record.address, record.key) if state == "running" else None
        if activity is None:
            return _waking("starting")
        if activity.sleeping:
            return _waking("recovering" if self._records.sleep_operation(profile) else "sleeping")
        return _waking("ready")

    def _usage(self, profile: str) -> Json:
        record = self._records.machine(profile)
        if record is None:
            return {"error": _NO_MACHINE}
        now = self._clock()
        return {
            "machine_id": record.machine_id,
            "seconds": self._records.total_awake_seconds(profile, now),
            "hour_usd": self._computer_hour_usd,
            "pricing_configured": self._computer_hour_usd > 0,
            "uncertain": self._records.uncertain(profile),
            "storage_month_usd": self._storage_month_usd,
            "server_month_usd": self._server_month_usd,
            "out_of_hours": self._out_of_hours(profile, now),
        }

    async def _inspect(self, profile: str) -> Json:
        record = self._records.machine(profile)
        if record is None:
            return {"error": f"{profile} has no cloud computer."}
        if self._fleet is None:
            return _not_set_up()
        return dict(await self._fleet.inspect(record.machine_id))

    async def _list(self) -> Json:
        month = _month(self._clock())
        listed: list[Json] = []
        for profile, record in self._records.machines().items():
            state = "unknown" if self._fleet is None else await self._fleet.state(record.machine_id)
            listed.append(
                {
                    "profile": profile,
                    "machine_id": record.machine_id,
                    "address": record.address,
                    "state": state,
                    "runtime_estimated": True,
                    "runtime_uncertain": self._records.uncertain(profile),
                    "awake_hours": round(self._records.awake_seconds(profile, month) / 3600, 1),
                }
            )
        return {"machines": listed}


def _wake_reason(request: Json) -> str:
    reason = request.get("reason")
    return " ".join(reason.split())[:80] if isinstance(reason, str) else ""


def _waking(state: ComputerLifecycle, reason: str = "") -> Json:
    return {"state": state, "reason": reason}


def _not_set_up() -> Json:
    return {
        "error": f"The machine broker has no AWS settings yet ({paths.MACHINE_SETTINGS}).",
        "not_set_up": True,
    }


def _month(now: float) -> str:
    return time.strftime("%Y-%m", time.gmtime(now))


def _utc_day(at: float) -> date:
    return datetime.fromtimestamp(at, UTC).date()
