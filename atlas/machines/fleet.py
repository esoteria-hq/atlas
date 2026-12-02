"""The machines the broker runs, behind one interface: AWS on the server (`atlas.machines.aws`).

A machine is pending (starting), running, stopping, stopped (asleep), or gone (deleted, or never
there). Each is created for one profile, with its own private address.
"""

from dataclasses import dataclass
from typing import Literal, Protocol

type MachineState = Literal["pending", "running", "stopping", "stopped", "gone"]
# As EC2 says (DescribeSnapshots' State): only a completed snapshot can be restored.
type SnapshotState = Literal["pending", "completed", "error", "recoverable", "recovering"]


@dataclass(frozen=True)
class NewMachine:
    machine_id: str
    # Its private IPv4 address, which the profile reaches it at.
    address: str
    hibernate: bool = False
    image_id: str = ""


@dataclass(frozen=True)
class Snapshot:
    """A snapshot of a machine's data disk the broker took."""

    snapshot_id: str
    # When it was taken, in seconds since the epoch.
    taken_at: float
    state: SnapshotState


class Fleet(Protocol):
    async def create(self, profile: str, *, token: str = "") -> NewMachine:
        """A new machine for `profile`, starting up."""
        ...

    async def delete(self, machine_id: str) -> None:
        """Delete the machine and its disks."""
        ...

    async def cancel_creation(self, profile: str, token: str) -> None: ...

    async def start(self, machine_id: str) -> None: ...

    async def hibernate(self, machine_id: str) -> None: ...

    async def reboot(self, machine_id: str) -> None:
        """Restart a running machine whose service stopped answering; its disks stay."""
        ...

    async def sleep(self, machine_id: str) -> None:
        """Ordinary stop, without retaining memory; the separate data disk stays."""
        ...

    async def state(self, machine_id: str) -> MachineState: ...

    async def inspect(self, machine_id: str) -> dict[str, object]:
        """What the machine was given that matters to its isolation: its instance role (None)
        and whether instance metadata is enabled ("disabled")."""
        ...

    async def snapshot(self, profile: str, machine_id: str) -> None:
        """Start an incremental snapshot of the machine's data disk, kept as `profile`'s."""
        ...

    async def snapshots_of(self, profile: str) -> list[Snapshot]:
        """The snapshots `snapshot` took of `profile`'s data disks, whichever machine they
        came from; never the operator's daily or migration points."""
        ...

    async def delete_snapshot(self, snapshot_id: str) -> None: ...
