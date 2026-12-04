"""Prompts that carry context for a brief, financial work, or the Rolodex."""

import pytest

from tests.prompt_command_cases import dump, prompt_and_tools


@pytest.mark.parametrize(
    "surface",
    [
        "brief",
        "financial",
        "rolodex",
    ],
)
def test_every_kind_of_run_builds_its_prompt_and_tools(
    capsys: pytest.CaptureFixture[str], surface: str
) -> None:
    prompt, tools = prompt_and_tools(dump(capsys, "--surface", surface))

    assert prompt.strip() and tools
