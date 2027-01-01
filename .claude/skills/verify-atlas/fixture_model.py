"""The scripted model of every verify-atlas fixture engine: the tests' fake, set up as the tests'
`fake_openai` (`tests/suite_fixtures.py`) sets it up, so a fixture run meets Auto Review and the
Coordinator as a test does. Auto Review holds each action that reaches people on its own card (a
send, an invitation: `hold_what_reaches_people`, as the tests of those cards do) and allows the
rest nobody scripted a verdict for; a run whose cards were all decided and that nothing else
scripted ends on `DECIDED`, a line the user may read in the chat (the tests' fake ends on its own
words, which no user sees); the Coordinator decides nothing, so a change Atlas noticed is looked
into and a report shows as drafted. Without these, the first Coordinator run or Auto Review check
fails for want of a scripted answer. A guest's day 2 and day 6 asks are said as Atlas would say
them (`GUEST_ASKS`), and the guest's answer is thanked (`THANKED`)."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import yaml

from atlas import paths
from atlas.proactive.guest_asks import ASKING
from atlas.store.guest_feedback import AskDay
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation, task_note
from tests.fakes.reviewer import allowed, hold_what_reaches_people
from tests.fakes.side_calls import (
    is_auto_review_call,
    is_coordinator_call,
    is_financial_call,
    is_side_call,
)

# Atlas's line in the chat after the user decided every card a run raised, when the fixture
# scripted nothing for that run: a plain reply, as Atlas confirms a decision in a line.
DECIDED = "Okay."
# What Atlas says on a guest's day 2 and day 6 (`proactive.guest_asks`), and to their answer.
GUEST_ASKS: dict[AskDay, str] = {
    2: "How's your first day with Atlas been? What did you try, and was anything confusing?"
    " Your answer goes straight to the team.",
    6: "Your free week ends tomorrow. Would you pay to keep Atlas, and if not, why not?"
    " Your answer goes straight to the team.",
}
THANKED = "Thanks, that helps. I've passed it to the team."


def use_scripted_openai_models(run_folder: Path) -> None:
    """Point a scripted fixture's models.yaml at gpt-6-luna (FakeOpenAI), matching the test suite
    (`tests/suite_fixtures.py`), so Connect Google isn't blocked by the shipped DeepSeek default."""
    settings = yaml.safe_load(paths.models_file().read_text())
    settings["llm"]["model"] = "gpt-6-luna"
    if isinstance(settings["llm"].get("reviewer"), dict):
        settings["llm"]["reviewer"]["model"] = "gpt-6-luna"
    target = run_folder / "models.yaml"
    target.write_text(yaml.safe_dump(settings))
    paths.models_file = lambda: target


def scripted_model() -> FakeOpenAI:
    home = paths.atlas_home().resolve()
    if home.name == "home":
        use_scripted_openai_models(home.parent)
    model = FakeOpenAI(
        side_calls=is_side_call, isolated_calls=is_financial_call, reserved=is_auto_review_call
    )
    model.fallback_reply(DECIDED, when=_review_continuation)
    model.fallback_reply(allowed(), when=is_auto_review_call)
    hold_what_reaches_people(model)
    model.fallback_reply("Nothing to decide.", when=is_coordinator_call)
    model.fallback_reply(THANKED, when=_answers_an_ask)
    for day, words in GUEST_ASKS.items():
        said = ToolCall("SendToUser", {"content": words, "end_turn": True})
        model.fallback_reply(said, when=_asks(day))
    model.fallback_reply(
        ToolCall(
            "SendToUser",
            {
                "content": (
                    "I flagged a proactive update for you from Atlas's background check. "
                    "Let me know if you want me to follow up."
                ),
                "end_turn": True,
            },
        ),
        when=_primary_proactivity_delivery,
    )
    model.fallback_reply(
        ToolCall(
            "SendToUser",
            {
                "content": (
                    "Globex renewed for another year. Nothing new was asked; "
                    "the renewal stands as it was."
                ),
                "end_turn": True,
            },
        ),
        when=lambda body: (
            _primary_proactivity_delivery(body)
            and "Globex renewed for another year" in _last_user_words(body)
        ),
    )
    model.fallback_reply(
        ToolCall(
            "SendToUser",
            {
                "content": "Your routine finished and I logged the update.",
                "end_turn": True,
            },
        ),
        when=_primary_routine_delivery,
    )
    return model


def _primary_proactivity_delivery(body: dict[str, Any]) -> bool:
    return "[BackgroundTaskCompletion] Atlas surfaced a " in _last_user_words(body)


def _primary_routine_delivery(body: dict[str, Any]) -> bool:
    return "[BackgroundTaskCompletion] Your routine " in _last_user_words(body)


def _last_user_words(body: dict[str, Any]) -> str:
    users = [item for item in conversation(body) if item.get("role") == "user"]
    return json.dumps(users[-1].get("content")) if users else ""


def _asks(day: AskDay) -> Callable[[dict[str, Any]], bool]:
    def asking(body: dict[str, Any]) -> bool:
        return ASKING[day] in _last_user_words(body)

    return asking


def _answers_an_ask(body: dict[str, Any]) -> bool:
    """The guest's own reply in the chat Atlas asked them in."""
    asked = "of the user's free week"
    return asked in json.dumps(conversation(body)) and asked not in _last_user_words(body)


def _review_continuation(body: dict[str, Any]) -> bool:
    """The run's turn after every card it raised was decided, as `tests/suite_fixtures.py` reads
    it."""
    frame = task_note(body).partition("[CURRENT TASK]\n")[2]
    try:
        # The state is the note's first JSON; reference context may follow it.
        state, _ = json.JSONDecoder().raw_decode(frame[frame.index("{") :])
        cards = json.loads(state["action_cards"])
        return bool(cards) and all(c["status"] not in {"pending", "sending"} for c in cards)
    except (ValueError, KeyError, TypeError):
        return False
