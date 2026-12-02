"""A pretend fleet of cloud computers for the machine broker's tests: machines in memory, each
with a state and a service that answers once it has booted. Not a pretend AWS: the broker's EC2
adapter (`atlas.machines.aws`) is proven by hand on the real account, since a fake EC2 would prove
nothing real.

    fleet.boot(machine_id)          # a starting machine is up and its service answers
    fleet.machines[machine_id]      # its profile, address, state, and how long it has been idle
    fleet.snapshots                 # every data-disk snapshot, oldest first, as `clock` timed it
    fleet.new_snapshot_state = "pending"   # snapshots asked for from now on are still being made
    fleet.snapshots[-1].state = "error"    # ...and that one failed
"""

import time
from collections.abc import Callable
from dataclasses import dataclass, field

from atlas.machines.fleet import MachineState, NewMachine, Snapshot, SnapshotState
from atlas.machines.probe import Activity


@dataclass
class PretendMachine:
    profile: str
    address: str
    state: MachineState = "pending"
    service_up: bool = False
    # Seconds its service says nothing has used it; 0 while something does.
    idle_for: float = 0.0
    sleeping: bool = False
    keys_probed_with: list[str] = field(default_factory=list[str])


@dataclass
class PretendSnapshot:
    snapshot_id: str
    profile: str
    machine_id: str
    taken_at: float
    state: SnapshotState = "completed"


class PretendFleet:
    def __init__(self, clock: Callable[[], float] = time.time) -> None:
        self._clock = clock
        self.machines: dict[str, PretendMachine] = {}
        self.snapshots: list[PretendSnapshot] = []
        # Set to make every snapshot request fail, as AWS refusing one would.
        self.snapshot_error: Exception | None = None
        # How many snapshots were asked for, refused ones too.
        self.snapshot_asks = 0
        # The state a snapshot asked for starts in; AWS's start pending, these complete at once.
        self.new_snapshot_state: SnapshotState = "completed"
        self.slept: list[str] = []
        self.started: list[str] = []
        self.rebooted: list[str] = []
        # Whether a restarted machine's service answers again (False: it stays hung).
        self.reboot_heals = True

    async def create(self, profile: str, *, token: str = "") -> NewMachine:
        machine_id = f"i-{len(self.machines) + 1:04d}"
        address = f"10.0.1.{len(self.machines) + 11}"
        self.machines[machine_id] = PretendMachine(profile, address)
        return NewMachine(machine_id, address)

    async def delete(self, machine_id: str) -> None:
        self.machines[machine_id].state = "gone"
        self.machines[machine_id].service_up = False

    async def cancel_creation(self, profile: str, token: str) -> None:
        for identity, machine in self.machines.items():
            if machine.profile == profile:
                await self.delete(identity)

    async def start(self, machine_id: str) -> None:
        self.started.append(machine_id)
        self.machines[machine_id].state = "pending"

    async def reboot(self, machine_id: str) -> None:
        self.rebooted.append(machine_id)
        self.machines[machine_id].state = "running"
        self.machines[machine_id].service_up = self.reboot_heals

    async def sleep(self, machine_id: str) -> None:
        self.slept.append(machine_id)
        self.machines[machine_id].state = "stopped"
        self.machines[machine_id].service_up = False

    async def hibernate(self, machine_id: str) -> None:
        await self.sleep(machine_id)

    async def state(self, machine_id: str) -> MachineState:
        machine = self.machines.get(machine_id)
        return "gone" if machine is None else machine.state

    async def inspect(self, machine_id: str) -> dict[str, object]:
        return {"instance_role": None, "metadata": "disabled"}

    async def snapshot(self, profile: str, machine_id: str) -> None:
        self.snapshot_asks += 1
        if self.snapshot_error is not None:
            raise self.snapshot_error
        self.take_snapshot(profile, machine_id, self._clock(), self.new_snapshot_state)

    async def snapshots_of(self, profile: str) -> list[Snapshot]:
        return [
            Snapshot(taken.snapshot_id, taken.taken_at, taken.state)
            for taken in self.snapshots
            if taken.profile == profile
        ]

    async def delete_snapshot(self, snapshot_id: str) -> None:
        self.snapshots = [taken for taken in self.snapshots if taken.snapshot_id != snapshot_id]

    def take_snapshot(
        self, profile: str, machine_id: str, at: float, state: SnapshotState = "completed"
    ) -> None:
        """A snapshot of `machine_id`'s data disk, taken at `at`."""
        number = max((int(taken.snapshot_id[5:]) for taken in self.snapshots), default=0) + 1
        self.snapshots.append(PretendSnapshot(f"snap-{number:04d}", profile, machine_id, at, state))

    @property
    def snapshotted(self) -> list[str]:
        """The machine each snapshot still kept was taken of, oldest first."""
        return [taken.machine_id for taken in self.snapshots]

    def boot(self, machine_id: str) -> None:
        """A starting machine finished booting: running, its service answering."""
        self.machines[machine_id].state = "running"
        self.machines[machine_id].service_up = True

    def stop_all(self) -> None:
        for machine in self.machines.values():
            machine.state, machine.service_up = "stopped", False

    async def probe(self, address: str, key: str) -> Activity | None:
        """What the machine at `address`'s service says, as the broker asks it with `key`."""
        for machine in self.machines.values():
            if machine.address == address and machine.state == "running" and machine.service_up:
                machine.keys_probed_with.append(key)
                return Activity(idle_for=machine.idle_for, sleeping=machine.sleeping)
        return None

    async def prepare(self, address: str, key: str, idle_for: float) -> bool:
        """The external service atomically refuses newly active use before idle shutdown."""
        for machine in self.machines.values():
            if (
                machine.address == address
                and machine.service_up
                and (machine.sleeping or machine.idle_for >= idle_for)
            ):
                machine.sleeping = True
                return True
        return False

    async def resume(self, address: str, key: str) -> bool:
        for machine in self.machines.values():
            if machine.address == address and machine.service_up:
                machine.sleeping = False
                machine.idle_for = 0
                return True
        return False

    async def prepare_hibernation(
        self, address: str, key: str, idle_for: float, identity: str
    ) -> bool:
        return await self.prepare(address, key, idle_for)

    async def recover(self, address: str, key: str) -> dict[str, object] | None:
        return None
