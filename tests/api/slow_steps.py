"""A step that runs until the test lets it finish, so a message the user sends meanwhile waits for
it and reaches the run's next model call ("steered")."""

from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.fakes.reviewer import allowed
from tests.fakes.side_calls import is_auto_review_call

_SKILL = (
    "---\nname: pricing-notes\ndescription: How the user writes pricing notes\n---\n"
    "Lead with the number."
)


def slow_step(fake_openai: FakeOpenAI) -> tuple[ToolCall, Hold]:
    """A call saving a skill, whose Auto Review waits at the returned hold until released."""
    reviewing = Hold()
    fake_openai.reply(reviewing, allowed(), when=is_auto_review_call)
    return ToolCall("UpdateSkill", {"files": {"SKILL.md": _SKILL}}), reviewing
