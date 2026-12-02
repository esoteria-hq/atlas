"""The skills a conversation loaded, read from its `Skill` results, a stored session's
`skill_view` ones (its old name) among them."""

from atlas.harness.skill_loads import SkillLoad, skill_loads
from atlas.store.sessions import Message


def test_a_skill_loaded_under_the_old_name_is_a_load() -> None:
    messages = [
        Message(
            "tool", '{"name": "renewals", "version": 2}', tool_call_id="a", tool_name="skill_view"
        ),
        Message("tool", '{"name": "pricing", "version": 5}', tool_call_id="b", tool_name="Skill"),
        Message("tool", '{"matches": []}', tool_call_id="c", tool_name="Skill"),
    ]

    assert skill_loads(messages) == [SkillLoad("renewals", 2), SkillLoad("pricing", 5)]
