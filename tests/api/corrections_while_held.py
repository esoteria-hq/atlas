"""Sending a message while a scripted model call is held. The run takes it only once the call it
waits for has finished, so the submit is answered only after the hold is released
(docs/adr/2026-11-04-a-message-sent-while-atlas-works-waits-for-the-step.md). Use with the
`handed` fixture (tests/api/conftest.py)."""

import threading

from tests.api.rpc import Json, Rpc
from tests.fakes.fake_openai import Hold
from tests.waits import HANG_GUARD


class Handed:
    """Counts the messages handed to a run going (`RunControl.correct`), so a test can let a
    held call finish once the run has every message it sent meanwhile."""

    def __init__(self) -> None:
        self._count = 0
        self._changed = threading.Condition()

    @property
    def count(self) -> int:
        with self._changed:
            return self._count

    def note(self) -> None:
        with self._changed:
            self._count += 1
            self._changed.notify_all()

    def wait_for(self, total: int) -> bool:
        """Block until `total` messages in all have been handed; False after `HANG_GUARD`."""
        with self._changed:
            return self._changed.wait_for(lambda: self._count >= total, HANG_GUARD)


def correct_while_held(
    rpc: Rpc, session_id: str, text: str, hold: Hold, handed: Handed, **more: object
) -> Json:
    """Send `text` (with any further submit fields in `more`) while the model call is held, let
    the call finish once the run has it, and return the submit's answer."""
    before = handed.count
    sent = rpc.send("prompt.submit", {"session_id": session_id, "text": text, **more})
    assert handed.wait_for(before + 1), "the run was never handed the message"
    hold.release()
    return rpc.answer(sent)
