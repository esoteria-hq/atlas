"""Model history keeps transient pictures, anchored tool disclosures, and the frozen browser
trial."""

from typing import TYPE_CHECKING

from atlas.harness import compose_instructions, conversation_notes
from atlas.harness.browser_history import enabled, for_request
from atlas.harness.openai_transport import ModelRequest
from atlas.harness.tool_disclosure import apply_disclosures
from atlas.store.sessions import Message

if TYPE_CHECKING:
    from atlas.harness.loop import RunContext

# Output is billed as produced, so the cap costs nothing.
RUN_ANSWER_TOKENS = 16_000


def model_history(run: "RunContext") -> list[Message]:
    """Preserve stored history; a trial uses the frozen prompt version, not a mid-run toggle."""
    history = conversation_notes.history(run)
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


def model_request(run: "RunContext", *, grace: bool) -> ModelRequest:
    """Each call is the one before plus what happened since
    (docs/adr/2026-10-22-the-conversation-is-written-once.md)."""
    history = model_history(run)
    origin = run.tool_context.run
    read_only = (
        origin.trigger == "compose"
        and not origin.subagent
        and not (grace or run.answering or run.output_limited)
        and bool(history)
        and history[-1].role == "user"
        and not history[-1].summary
        and len(history[-1].pictures) == 1
        and "Connected app on screen:" not in (history[-1].api_content or "")
        and "Highlighted text" not in (history[-1].api_content or "")
        and compose_instructions.window_question(history[-1].content)
    )
    return ModelRequest(
        run.instructions,
        history,
        run.effort,
        RUN_ANSWER_TOKENS,
        run.tools,
        cache_scope=run.cache_scope or run.session_id,
        runs_own=True,
        window_question=read_only,
        calls_allowed=not grace and not run.answering,
        recorded_tool_outputs=run.recorded_tool_outputs,
        reasoning_summary=run.reasoning_summary,
        note=conversation_notes.private_request(run, grace),
    )


def take_sent_request(run: "RunContext") -> ModelRequest | None:
    """Consume `run.last_request` when it matches a `grace=False` estimate, else None."""
    sent = run.last_request
    run.last_request = None
    if sent is None or (sent[1] and run.output_limited):
        return None
    return sent[0]
