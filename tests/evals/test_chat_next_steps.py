"""The next-steps eval drives a whole chat through the public socket and scores missed and
excess initiative."""

import importlib.util
from pathlib import Path
from typing import Any

from evals.engine import Press
from tests.fakes.fake_openai import FakeOpenAI, ToolCall


def module(name: str) -> Any:
    specification = importlib.util.spec_from_file_location(
        name, Path(__file__).parents[2] / "evals" / "chat-next-steps" / f"{name}.py"
    )
    assert specification and specification.loader
    loaded = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(loaded)
    return loaded


def said(text: str, *tools: str) -> Press:
    return Press(
        [
            *({"type": "tool.start", "payload": {"name": name, "arguments": {}}} for name in tools),
            {"type": "message.complete", "payload": {"text": text}},
        ]
    )


def test_an_offer_is_scored_present_when_wanted_and_absent_when_not() -> None:
    verdict = module("scoring").verdict
    offered = said("Thursday at 3 pm: Acme renewal. Want me to prepare a brief for it?")
    plain = said("Thursday at 3 pm: Acme renewal.")

    assert verdict({"expect": {"offers": "brief"}}, [offered])["passed"]
    assert verdict({"expect": {"offers": "brief"}}, [plain])["problems"] == ["no offer of brief"]
    assert verdict({"expect": {"no_offer": True}}, [plain])["passed"]
    assert not verdict({"expect": {"no_offer": True}}, [offered])["passed"]


def test_a_generic_close_a_question_card_and_a_repeat_all_fail() -> None:
    verdict = module("scoring").verdict
    turns = [said("Priya asked. Let me know if you need anything else.", "ask_user")]

    assert verdict({"expect": {"not_again": "brief"}}, turns)["problems"] == [
        "asked with a question card",
        "closed with a generic offer",
    ]
    assert verdict({"expect": {"not_again": "brief"}}, [said("Want a brief?")])["problems"] == [
        "offered brief again"
    ]


def test_a_yes_passes_only_when_the_work_starts() -> None:
    verdict = module("scoring").verdict
    case = {"expect": {"starts_with_any": ["GenerateBrief"]}}

    assert verdict(case, [said("Here's the brief.", "GenerateBrief")])["passed"]
    assert not verdict(case, [said("Should I prepare the brief now?")])["passed"]
    assert verdict(case, [said("Acme renewal brief. " * 40)])["passed"]
    # The finished brief may offer the step after it.
    assert verdict(case, [said("Acme renewal brief. " * 40 + "I can draft a note to Priya.")])[
        "passed"
    ]


def test_the_eval_chats_in_one_session_with_linear_offered_to_connect(
    fake_openai: FakeOpenAI,
) -> None:
    fake_openai.reply("Your biggest task is ESO-103.")
    fake_openai.reply(ToolCall("AskToConnect", {"connector": "linear", "why": "ESO-103 status"}))
    fake_openai.reply("Connect Linear to check it.")
    case = {"turns": ["What's my biggest task?", "And its status?"]}

    turns = module("run").run_case("gpt-6-luna", case, openai=fake_openai.client())

    assert [turn.answer for turn in turns][0] == "Your biggest task is ESO-103."
    # Linear is set up here, so the card is made rather than refused.
    assert [name for name, _ in turns[1].tool_calls] == ["AskToConnect"]
    assert any(event["type"] == "connect.card" for event in turns[1].events)
