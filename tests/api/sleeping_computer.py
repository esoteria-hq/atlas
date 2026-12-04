"""A computer that sleeps as a test says: the kernel's count of time asleep, read at the engine's
own moment, so the clock moving past a sleep's end and the count growing reach the engine as one,
as both do on a real wake."""

from dataclasses import dataclass, field
from datetime import datetime

from atlas.store.computer_sleeps import Gauge


@dataclass
class SleepingComputer:
    boot_at: float = 0.0
    sleeps: list[tuple[float, float]] = field(default_factory=list[tuple[float, float]])

    def __call__(self, now: float) -> Gauge:
        asleep = sum(end - start for start, end in self.sleeps if end <= now)
        return Gauge(self.boot_at, asleep)

    def sleep(self, start: datetime, end: datetime) -> None:
        """Sleep from `start` to `end`; the engine sees it once its clock reaches `end`."""
        self.sleeps.append((start.timestamp(), end.timestamp()))
