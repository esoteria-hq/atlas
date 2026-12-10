"""A media capability whose model isn't configured yet puts up a Model setup card in chat: the
card is the ask, and once configured Atlas resumes automatically."""

import json

from atlas.store import checkpoints, model_setup_cards
from atlas.store.model_setup_cards import CAPABILITY_NAMES, ModelCapability
from atlas.tools.card_claims import now_a_card
from atlas.tools.registry import ToolContext


def model_setup_card_instead(
    context: ToolContext,
    capability: ModelCapability,
    why: str,
) -> str | None:
    """In a chat with a stored session, put up a Model setup card for `capability` and return its
    tool output JSON. Returns None outside a chat or when no stored session exists (unit tests)."""
    call_id = context.run_state.tool_call_id
    if context.run_state.trigger != "chat" or not context.session_id or not call_id:
        return None
    exists = context.database.execute(
        "SELECT 1 FROM sessions WHERE id=?", (context.session_id,)
    ).fetchone()
    if exists is None:
        return None
    task = context.run_state.task
    card = model_setup_cards.ask(
        context.database,
        model_setup_cards.ModelSetupAsk(
            session_id=context.session_id,
            tool_call_id=call_id,
            capability=capability,
            why=" ".join(why.split()) or f"to use {CAPABILITY_NAMES[capability].lower()}",
            now=context.clock().timestamp(),
            task_id=task.id if task else None,
            instruction_revision=(
                context.run_state.instruction_revision
                or checkpoints.revision(context.database, task)
            )
            if task
            else None,
        ),
    )
    name = CAPABILITY_NAMES[capability]
    return json.dumps(
        {
            "card": now_a_card(f"Setting up {name}", card.id),
            "model_setup_card": card.id,
            "capability": capability,
            "message": (
                f"No {name.lower()} is configured yet, so a setup card is now shown below asking "
                "the user to add one; this request will continue automatically once they set it up."
            ),
        },
        ensure_ascii=False,
    )


def made_a_model_setup_card(result: dict[str, object]) -> bool:
    """Whether a tool call's result put up a Model setup card, which ends the run."""
    return bool(result.get("model_setup_card"))
