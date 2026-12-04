"""The prompt command's output and the tools it sends."""

import json

import pytest

from atlas.cli import main


def dump(capsys: pytest.CaptureFixture[str], *args: str) -> str:
    main(["prompt", *args])
    return capsys.readouterr().out


def prompt_and_tools(out: str) -> tuple[str, list[str]]:
    """The dump's system prompt and the names of the tools it lists as sent."""
    prompt = out.split("=== System prompt", 1)[1].split("\n", 1)[1].split("=== Tools", 1)[0]
    tools = out.split("=== Tools", 1)[1].split("\n", 1)[1].split("=== Summary", 1)[0]
    return prompt, [tool["name"] for tool in json.loads(tools)]
