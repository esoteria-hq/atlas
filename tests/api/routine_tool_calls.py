"""The `routine` tool as a scripted model calls it in engine tests: a create or update comes after
reading the writing-routines skill in the same run, as the tool requires."""

from typing import Any

from tests.fakes.fake_openai import FakeOpenAI, Matcher, ToolCall

READ_THE_SKILL = ToolCall("Skill", {"name": "writing-routines"})


def creates(
    fake_openai: FakeOpenAI, routine: dict[str, Any], *, when: Matcher | None = None
) -> None:
    """Script the model's next two calls (those `when` accepts): read the skill, then create
    `routine`."""
    fake_openai.reply(READ_THE_SKILL, when=when)
    fake_openai.reply(ToolCall("UpdateRoutine", {"action": "create", **routine}), when=when)
