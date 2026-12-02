"""Model history keeps transient pictures and the session's frozen browser trial."""

from typing import TYPE_CHECKING

from atlas.harness import conversation_notes
from atlas.harness.browser_history import enabled, for_request
from atlas.store.sessions import Message

if TYPE_CHECKING:
    from atlas.harness.loop import RunContext


def model_history(run: "RunContext") -> list[Message]:
    """Preserve stored history; a trial uses the frozen prompt version, not a mid-run toggle."""
    history = conversation_notes.history(run)
    if enabled(run.connection, run.session_id):
        return for_request(
            run.session_id, history, now=run.now(), recorded=run.recorded_tool_outputs
        )
    return history
