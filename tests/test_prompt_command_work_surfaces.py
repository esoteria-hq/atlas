"""Prompts for scheduled work and its subagents."""

import pytest

from tests.prompt_command_cases import dump, prompt_and_tools


@pytest.mark.parametrize(
    "surface",
    [
        "routine",
        "openItemCheck",
        "brief",
        "round",
        "coordinator",
        "financial",
        "rolodex",
    ],
)
def test_every_kind_of_run_builds_its_prompt_and_tools(
    capsys: pytest.CaptureFixture[str], surface: str
) -> None:
    prompt, tools = prompt_and_tools(dump(capsys, "--surface", surface))

    assert prompt.strip() and tools
