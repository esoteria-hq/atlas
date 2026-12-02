"""A press's answer says on its opening line whether it is text to type or words to read."""

import pytest

from atlas.harness.compose_instructions import declared_kind


@pytest.mark.parametrize(
    ("reply", "kind", "shown"),
    [
        ("[to type]\nThursday works for me.", True, "Thursday works for me."),
        ("[to read]\n\nThe total is $4,200.", False, "The total is $4,200."),
        ("  [TO TYPE]  \r\nHi Priya,\n\nThanks.", True, "Hi Priya,\n\nThanks."),
        ("[to type] Thursday works.", True, "Thursday works."),
        ("[to type]\n    indented first line", True, "    indented first line"),
        ("[to read]", False, ""),
        ("Thursday works for me.", None, "Thursday works for me."),
        ("I'd say [to type] here.", None, "I'd say [to type] here."),
        ("[to typo]\nHi", None, "[to typo]\nHi"),
    ],
)
def test_the_opening_line_says_the_kind_and_is_taken_off(
    reply: str, kind: bool | None, shown: str
) -> None:
    assert declared_kind(reply) == (kind, shown)
