"""Drive explicit campaign review and inspect the retained operation as the next turn reads it."""

from typing import Any

from tests.api.rpc import Rpc
from tests.api.test_ws_approvals import decide, updates_until_settled
from tests.api.tool_runs import tool_output
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import until


def approve_campaign_action(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    name: str,
    arguments: dict[str, Any],
    prepared: dict[str, Any] | None,
    *,
    session_id: str,
) -> dict[str, Any]:
    """Click a prepared action, then, on the user's next message, read the settled operation
    without resending."""
    cards = [
        card for card in rpc.call("approval.list")["cards"] if card["session_id"] == session_id
    ]
    if not cards:
        assert prepared is not None
        return prepared
    [card] = cards
    decide(rpc, card, "approve")
    done = updates_until_settled(rpc)[-1]
    if done["status"] == "unknown":
        return {
            **(prepared or {}),
            "status": "uncertain",
            "error": done["problem"],
            "uncertain": True,
        }
    # The click woke Atlas in the chat (`api/chat_wakes.py`): that turn ends before the user
    # writes, so it takes none of the replies scripted for their next message.
    after_the_wake(rpc, session_id)
    # The chat turn ended with the card: the user's next message is where Atlas reads it.
    fake_openai.reply(ToolCall(name, arguments, call_id="after-review"))
    fake_openai.reply("Read the settled campaign receipt.")
    rpc.submit(session_id, "Did it go?")
    return tool_output(fake_openai, "after-review")


def after_the_wake(rpc: Rpc, session_id: str) -> None:
    """Wait for the turn a chat card's click woke to end, then let its events go: a turn whose
    first words are Atlas's own "[The user pressed ...]". Called once the card was heard settled:
    Atlas starts the wake before any client hears that (`chat_wakes`), so a chat without one by
    then has none coming."""

    def tasks() -> list[dict[str, Any]]:
        return rpc.call("task.list", {"session_id": session_id})["tasks"]

    if not any(t["instruction"].startswith("[The user pressed ") for t in tasks()):
        return
    until(lambda: all(t["status"] not in {"ready", "running"} for t in tasks()))
    rpc.received()


def requested_campaign_action(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    name: str,
    arguments: dict[str, Any],
    *,
    prompt: str,
    call_id: str,
) -> dict[str, Any]:
    """Request campaign work, approve its card when required and consume the resumed result."""
    submitted = False
    fake_openai.reply(ToolCall(name, arguments, call_id=call_id))
    fake_openai.reply(
        "Processed the requested campaign work.",
        when=lambda body: (
            not submitted and any(item.get("call_id") == call_id for item in body.get("input", []))
        ),
    )
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, prompt)
    submitted = True
    try:
        prepared = tool_output(fake_openai, call_id)
    except StopIteration:
        prepared = None
    return approve_campaign_action(
        fake_openai, rpc, name, arguments, prepared, session_id=session_id
    )
