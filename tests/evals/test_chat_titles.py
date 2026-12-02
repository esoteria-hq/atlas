"""The chat-title eval: its scorer passes a named question and an unnamed greeting, and a run sends
Atlas's own title call for a case's first message, here on the fake OpenAI."""

import asyncio
import importlib.util
from pathlib import Path
from typing import Any

from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.side_calls import is_title_call

HERE = Path(__file__).parents[2] / "evals" / "chat-titles"


def module(name: str) -> Any:
    specification = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    assert specification and specification.loader
    loaded = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(loaded)
    return loaded


def test_a_question_passes_when_named_and_fails_when_taken_for_a_greeting() -> None:
    scoring = module("scoring")

    named = scoring.scored("time", True, '{"title": "Today\'s time"}')
    greeted = scoring.scored("time", True, '{"title": "Friendly greeting"}')

    assert (named["passed"], named["title"]) == (True, "Today's time")
    assert (greeted["passed"], greeted["title"]) == (False, None)


def test_a_greeting_passes_only_when_left_unnamed() -> None:
    scoring = module("scoring")

    assert scoring.scored("hi", False, '{"title": "Friendly greeting"}')["passed"] is True
    assert scoring.scored("hi", False, '{"title": "Saying hello"}')["passed"] is False


def test_every_case_is_named_once_and_both_kinds_are_there() -> None:
    cases = module("cases").cases()

    assert len({case.name for case in cases}) == len(cases)
    assert {case.has_topic for case in cases} == {True, False}


def test_a_run_sends_atlas_title_call_with_the_first_message(fake_openai: FakeOpenAI) -> None:
    fake_openai.reply('{"title": "Today\'s time"}', when=is_title_call)

    answer = asyncio.run(
        module("run").answer_to("What's the time today?", "deepseek-flash", fake_openai.client())
    )

    assert module("scoring").scored("time", True, answer)["passed"] is True
    [sent] = fake_openai.side_requests
    assert "What's the time today?" in str(sent["input"])
