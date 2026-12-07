"""Who holds each task of the pretend cloud computer (`tests.fakes.fake_cloud_computer`), as the
service keeps it: one holder and epoch per task (`cloud_computer/cloud_computer/browsers.py`
`control`), switched only by what names that task (Take over, Hand back, a demonstration starting
or the engine's restart dropping one still recording, a recording pausing), its epoch moving on
with each switch."""

from typing import Any


class TaskControls:
    def __init__(self) -> None:
        # Who holds a task none switched yet: Atlas, unless a test says the user took over before
        # the engine started.
        self.default = "atlas"
        self._held: dict[str | None, tuple[str, int]] = {}

    def holder_of(self, task_id: str | None) -> str:
        """Who holds `task_id`, in the service's word (`atlas` or the user's)."""
        return self._held.get(task_id, (self.default, 0))[0]

    def switch(self, task_id: str | None, holder: str) -> None:
        """`holder` takes `task_id`, its epoch moving on, unless it holds it already."""
        held, epoch = self._held.get(task_id, (self.default, 0))
        if held != holder:
            self._held[task_id] = (holder, epoch + 1)

    def wipe(self, task_id: str | None) -> None:
        """The service lost `task_id`'s data: back to the holder of a task none switched yet, at
        the first epoch."""
        self._held.pop(task_id, None)

    def state(self, task_id: str | None) -> dict[str, Any]:
        """`task_id`'s control state, as the service answers it (`ControlState`)."""
        holder, epoch = self._held.get(task_id, (self.default, 0))
        return {"holder": holder, "epoch": epoch}
