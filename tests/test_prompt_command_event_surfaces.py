"""Prompts for chat, events and computer use."""

import pytest

from tests.prompt_command_cases import dump, prompt_and_tools


@pytest.mark.parametrize(
    "surface",
    [
        "compose",
        "discussion",
        "wake",
        "connection_assessment",
        "first_discovery",
        "tidy_up",
        "computerUse",
    ],
)
def test_every_kind_of_run_builds_its_prompt_and_tools(
    capsys: pytest.CaptureFixture[str], surface: str
) -> None:
    prompt, tools = prompt_and_tools(dump(capsys, "--surface", surface))

    assert prompt.strip() and tools
