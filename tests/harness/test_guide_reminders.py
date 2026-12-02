"""Grok Bot's guide reminder, read from a run's history: which of a step's app calls bring a line,
and when the guide counts as opened."""

import json
from collections.abc import Mapping

from atlas.harness.guide_reminders import due, opened_guides, step_guides
from atlas.store.display_metadata import DisplayMetadata
from atlas.store.sessions import Message, ToolCall

_ids = iter(range(1, 1000))

GUIDES = {
    "SearchGoogleMethods": {"Google": "using-google"},
    "SearchEmailThreads": {"Google": "using-google", "Microsoft": "using-microsoft"},
    "SearchSlack": {"Slack": "using-slack"},
}


def _guides_of(name: str, arguments: str) -> Mapping[str, str]:
    return GUIDES.get(name, {})


def _step(*calls: tuple[str, Mapping[str, object], bool]) -> list[Message]:
    """One model step making `calls` (tool, arguments, whether it worked), then their results."""
    made = [ToolCall(f"call_{next(_ids)}", name, json.dumps(args)) for name, args, _ in calls]
    results = [
        Message(
            "tool",
            json.dumps({"ok": True} if ok else {"error": "Google refused the search."}),
            tool_call_id=call.call_id,
            tool_name=name,
            display_metadata=DisplayMetadata(ok=ok),
        )
        for call, (name, _, ok) in zip(made, calls, strict=True)
    ]
    return [Message("assistant", "", tool_calls=made), *results]


def _loaded(name: str, file_path: str | None = None) -> list[Message]:
    args = {"name": name, **({"file_path": file_path} if file_path else {})}
    made = ToolCall(f"call_{next(_ids)}", "Skill", json.dumps(args))
    result = Message(
        "tool",
        json.dumps({"name": name, "version": "v1", "content": "How to use it."}),
        tool_call_id=made.call_id,
        tool_name="Skill",
        display_metadata=DisplayMetadata(ok=True),
    )
    return [Message("assistant", "", tool_calls=[made]), result]


def test_an_unopened_guide_brings_grok_bots_sentence() -> None:
    assert due({"Google": "using-google"}, set()) == [
        'Before your next Google tool call, load the Google guide with Skill (name "using-google")'
        " and follow it."
    ]


def test_no_line_once_the_guide_is_loaded() -> None:
    assert due({"Google": "using-google"}, {"using-google", "deal-review"}) == []


def test_one_line_for_each_app_whose_guide_is_not_loaded() -> None:
    lines = due({"Google": "using-google", "Slack": "using-slack"}, {"using-slack"})
    assert len(lines) == 1 and "Google" in lines[0]
    assert len(due({"Google": "using-google", "Slack": "using-slack"}, set())) == 2


def test_a_steps_calls_bring_each_app_once() -> None:
    step = _step(
        ("SearchGoogleMethods", {"query": "files"}, True),
        ("SearchGoogleMethods", {"query": "sheets"}, True),
        ("SearchSlack", {"query": "Acme"}, True),
    )
    assert step_guides(step, _guides_of) == {"Google": "using-google", "Slack": "using-slack"}


def test_a_mail_search_over_two_apps_brings_both_guides() -> None:
    step = _step(("SearchEmailThreads", {"query": "Acme"}, True))
    assert step_guides(step, _guides_of) == {
        "Google": "using-google",
        "Microsoft": "using-microsoft",
    }


def test_a_failed_call_or_a_tool_with_no_guide_brings_none() -> None:
    step = _step(
        ("SearchGoogleMethods", {"query": "files"}, False),
        ("WebSearch", {"query": "Acme"}, True),
    )
    assert step_guides(step, _guides_of) == {}


def test_only_the_newest_step_counts() -> None:
    history = [
        *_step(("SearchSlack", {"query": "Acme"}, True)),
        *_step(("SearchGoogleMethods", {"query": "files"}, True)),
    ]
    assert step_guides(history, _guides_of) == {"Google": "using-google"}


def test_a_guide_counts_as_opened_when_its_own_instructions_were_loaded() -> None:
    history = [*_loaded("using-google"), *_loaded("using-slack", "references/search.md")]
    # A reference file alone is not the guide, as Grok Bot counts only a load of the guide itself.
    assert opened_guides(history) == {"using-google"}
    assert opened_guides([*_loaded("using-slack", "SKILL.md")]) == {"using-slack"}
