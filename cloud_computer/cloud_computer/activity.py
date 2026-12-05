"""Real cloud use and a persisted idle-sleep admission hold; passive viewing stays idle."""

import asyncio
import os
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path

from cloud_computer.file_flags import NOFOLLOW


class SleepHeld(Exception):
    """Idle shutdown rejected this request before any work was admitted."""


class Activity:
    def __init__(
        self, *, clock: Callable[[], float] = time.monotonic, sleep_file: Path | None = None
    ) -> None:
        self._clock = clock
        self._last_used = clock()
        self._using = 0
        self._generation = 0
        self._sleep_file = sleep_file
        self._sleeping = sleep_file is not None and sleep_file.exists()
        self._screen_generation = 0
        self.sleep_event = asyncio.Event()

    @property
    def screen_generation(self) -> int:
        return self._screen_generation

    @property
    def sleeping(self) -> bool:
        return self._sleeping

    @property
    def generation(self) -> int:
        return self._generation

    @contextmanager
    def in_use(self) -> Generator[None]:
        """Admit use synchronously before awaits; refuse without dispatch during idle shutdown."""
        if self._sleeping:
            raise SleepHeld
        self._using += 1
        self._generation += 1
        try:
            yield
        finally:
            self._using -= 1
            self.touch()

    def touch(self) -> None:
        self._last_used = self._clock()
        self._generation += 1

    def idle_for(self, *, held: bool) -> float:
        """Seconds since real use, zero while an admitted request or background work is active."""
        if self._using or held:
            self._last_used = self._clock()
            return 0.0
        return self._clock() - self._last_used

    def prepare_sleep(self, idle_for: float, *, held: bool, generation: int) -> bool:
        """Close admission only if no use arrived during the broker's active-work check.

        Persist before returning so a service restart cannot admit work behind an EC2 stop.
        An existing hold is idempotent; only the broker's resume releases it.
        """
        if self._sleeping:
            return True
        if self._using or held or generation != self._generation:
            return False
        if self._clock() - self._last_used < idle_for:
            return False
        if self._sleep_file is not None:
            descriptor = os.open(
                self._sleep_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | NOFOLLOW, 0o600
            )
            with os.fdopen(descriptor, "w") as file:
                file.write("prepared\n")
                file.flush()
                os.fsync(file.fileno())
        self._sleeping = True
        self._screen_generation += 1
        self.sleep_event.set()
        return True

    def resume(self) -> None:
        """Release idle admission after the broker establishes that no stop is pending."""
        if self._sleep_file is not None:
            self._sleep_file.unlink(missing_ok=True)
        self._sleeping = False
        self.sleep_event = asyncio.Event()
        self.touch()
