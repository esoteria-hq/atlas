"""Model history keeps transient pictures, anchored tool disclosures, and the frozen browser
trial."""

from typing import TYPE_CHECKING

from atlas.harness import conversation_notes, rlm_context
from atlas.harness.browser_history import enabled, for_request
from atlas.harness.tool_disclosure import apply_disclosures
from atlas.store.sessions import Message

if TYPE_CHECKING:
    from atlas.harness.loop import RunContext


def model_history(run: "RunContext") -> list[Message]:
    """Preserve stored history; a trial uses the frozen prompt version, not a mid-run toggle."""
    history = conversation_notes.history(run)
    if run.rlm is not None:
        history, offloaded = rlm_context.offload_history(history, run.rlm.workspace, run.rlm.policy)
        run.rlm.metrics.offloaded_user_chars = max(run.rlm.metrics.offloaded_user_chars, offloaded)
    if enabled(run.connection, run.session_id):
        history = for_request(
            run.session_id, history, now=run.now(), recorded=run.recorded_tool_outputs
        )
    pinned_catalog = [*run.tool_context.catalog.tool_catalog, *run.tool_context.catalog.left_out]
    if pinned_catalog:
        history = apply_disclosures(
            history,
            catalog=pinned_catalog,
            eager_names={tool["name"] for tool in run.tools},
        )
    return history
