"""The broker's records (root-only): each profile's machine (its id, private address and key)
and how long each was awake, by month. One JSON file, replaced atomically on every change."""

import json
import os
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast


@dataclass(frozen=True)
class MachineRecord:
    machine_id: str
    address: str
    # The key the profile's requests carry, which the broker's probes carry too.
    key: str
    hibernate: bool = False
    image_id: str = ""


class Records:
    def __init__(self, file: Path) -> None:
        self._file = file
        document = cast(dict[str, Any], json.loads(file.read_text())) if file.exists() else {}
        self._machines = {
            profile: MachineRecord(**record)
            for profile, record in cast(dict[str, Any], document.get("machines", {})).items()
        }
        self._observations = cast(dict[str, dict[str, Any]], document.get("observations", {}))
        self._stops = set(cast(list[str], document.get("stops", [])))
        self._sleep_operations = cast(dict[str, str], document.get("sleep_operations", {}))
        self._maintenance = cast(dict[str, dict[str, Any]], document.get("maintenance", {}))
        self._allocations = cast(dict[str, str], document.get("allocations", {}))
        self._stop_since = cast(dict[str, float], document.get("stop_since", {}))
        self._confirmed = set(cast(list[str], document.get("sleep_confirmed", [])))
        self._awake = cast(dict[str, dict[str, float]], document.get("awake", {}))
        self._unsnapshotted = cast(dict[str, float], document.get("unsnapshotted_since", {}))

    def machine(self, profile: str) -> MachineRecord | None:
        return self._machines.get(profile)

    def maintenance(self, profile: str) -> dict[str, Any]:
        return dict(self._maintenance.get(profile, {}))

    def maintain(self, profile: str, state: dict[str, Any]) -> None:
        self._maintenance[profile] = state
        self._save()

    def release_machines(self) -> list[MachineRecord]:
        candidates = [
            MachineRecord(**state["candidate"])
            for state in self._maintenance.values()
            if state.get("candidate")
        ]
        return [*self._machines.values(), *candidates]

    def machines(self) -> dict[str, MachineRecord]:
        """Every profile's machine, by profile, in name order."""
        return dict(sorted(self._machines.items()))

    def add(self, profile: str, record: MachineRecord) -> None:
        self._machines[profile] = record
        self._allocations.pop(profile, None)
        self._save()

    def replace_binding(self, profile: str, record: MachineRecord, identity: str) -> None:
        """Publish the replacement and its held recovery identity in one durable record."""
        self._machines[profile] = record
        self._sleep_operations[profile] = identity
        self._stops.discard(profile)
        self._stop_since.pop(profile, None)
        self._confirmed.discard(profile)
        self._save()

    def allocation(self, profile: str, token: str) -> str:
        identity = self._allocations.setdefault(profile, token)
        self._save()
        return identity

    def pending_allocation(self, profile: str) -> str:
        return self._allocations.get(profile, "")

    def remove(self, profile: str) -> None:
        self._machines.pop(profile, None)
        self._observations.pop(profile, None)
        self._stops.discard(profile)
        self._sleep_operations.pop(profile, None)
        self._maintenance.pop(profile, None)
        self._allocations.pop(profile, None)
        self._stop_since.pop(profile, None)
        self._confirmed.discard(profile)
        self._unsnapshotted.pop(profile, None)
        self._save()

    def stop_pending(self, profile: str) -> bool:
        return profile in self._stops

    def sleep_operation(self, profile: str) -> str:
        return self._sleep_operations.get(profile, "")

    def prepare_hibernation(self, profile: str, identity: str) -> None:
        self._sleep_operations[profile] = identity
        self._save()

    def finish_recovery(self, profile: str) -> None:
        self._sleep_operations.pop(profile, None)
        self._confirmed.discard(profile)
        self._save()

    def sleep_confirmed(self, profile: str) -> bool:
        return profile in self._confirmed

    def begin_stop(self, profile: str, now: float = 0) -> None:
        """Persist intent before AWS dispatch; a restart cannot report stale running as ready."""
        self._stops.add(profile)
        if self.sleep_operation(profile):
            self._confirmed.add(profile)
        self._stop_since.setdefault(profile, now)
        self._save()

    def finish_stop(self, profile: str) -> None:
        """Release intent only after AWS is observed stopped or gone."""
        if profile in self._stops:
            self._stops.remove(profile)
            self._stop_since.pop(profile, None)
            self._save()

    def unsnapshotted_since(self, profile: str) -> float | None:
        """Since when the machine's data disk has changes no snapshot holds; None once the
        snapshot after it stopped was taken."""
        return self._unsnapshotted.get(profile)

    def changed_since(self, profile: str, since: float) -> None:
        """The machine's data disk has changes since `since` (it woke, or was snapshotted then)."""
        self._unsnapshotted[profile] = since
        self._save()

    def snapshotted_asleep(self, profile: str) -> None:
        """The stopped machine's last changes are in a snapshot."""
        if self._unsnapshotted.pop(profile, None) is not None:
            self._save()

    def stop_since(self, profile: str) -> float:
        return self._stop_since.get(profile, 0)

    def awake_seconds(self, profile: str, month: str) -> float:
        """How long `profile`'s machine was awake in `month` ("2026-10")."""
        return self._awake.get(profile, {}).get(month, 0.0)

    def add_awake(self, profile: str, month: str, seconds: float) -> None:
        months = self._awake.setdefault(profile, {})
        months[month] = months.get(month, 0.0) + seconds
        self._save()

    def observe(self, profile: str, now: float, running: bool) -> None:
        """Account a known running interval once, retaining uncertain gaps conservatively.

        A backwards clock never moves the checkpoint back. Month boundaries split an
        interval; a restarted broker uses the same persisted checkpoint.
        """
        previous = self._observations.get(profile)
        if previous is not None:
            since = float(previous["at"])
            if now < since:
                return
            if previous["running"]:
                cursor = since
                while cursor < now:
                    date = datetime.fromtimestamp(cursor, UTC)
                    year, month = (
                        (date.year + 1, 1) if date.month == 12 else (date.year, date.month + 1)
                    )
                    boundary = datetime(year, month, 1, tzinfo=UTC).timestamp()
                    end = min(now, boundary)
                    months = self._awake.setdefault(profile, {})
                    key = date.strftime("%Y-%m")
                    months[key] = months.get(key, 0.0) + end - cursor
                    cursor = end
            uncertain = bool(previous.get("uncertain")) or (
                previous["running"] and (now - since > 120 or not running)
            )
        else:
            uncertain = False
        self._observations[profile] = {"at": now, "running": running, "uncertain": uncertain}
        self._save()

    def total_awake_seconds(self, profile: str, now: float) -> float:
        previous = self._observations.get(profile)
        if previous:
            self.observe(profile, now, bool(previous["running"]))
        return sum(self._awake.get(profile, {}).values())

    def uncertain(self, profile: str) -> bool:
        return bool(self._observations.get(profile, {}).get("uncertain"))

    def _save(self) -> None:
        document = {
            "machines": {profile: asdict(record) for profile, record in self._machines.items()},
            "awake": self._awake,
            "stops": sorted(self._stops),
            "observations": self._observations,
            "sleep_operations": self._sleep_operations,
            "maintenance": self._maintenance,
            "allocations": self._allocations,
            "stop_since": self._stop_since,
            "sleep_confirmed": sorted(self._confirmed),
            "unsnapshotted_since": self._unsnapshotted,
        }
        self._file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        staged = self._file.with_name(self._file.name + ".next")
        fd = os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as file:
            json.dump(document, file, indent=2, sort_keys=True)
            file.flush()
            os.fsync(file.fileno())
        os.replace(staged, self._file)
        directory = os.open(self._file.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
