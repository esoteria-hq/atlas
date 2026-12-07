"""Claude Code's flags for a job's live session are exactly the shared examples in
`tests/claude_code_flags.json`, which the Mac's coding jobs pass too."""

import json
from pathlib import Path
from typing import Any

import pytest

from cloud_computer.claude_code import flags

_EXAMPLES: list[dict[str, Any]] = json.loads(
    (Path(__file__).parent / "claude_code_flags.json").read_text()
)["examples"]
_TWINS = (
    "change claude_code.py's flags and desktop/src/main/coding-jobs/programs.ts's claudeFlags"
    " together, and tests/claude_code_flags.json with them: both sides pass that file"
)


@pytest.mark.parametrize("example", _EXAMPLES, ids=lambda example: str(example["name"]))
def test_a_sessions_flags_are_the_shared_examples(example: dict[str, Any]) -> None:
    given = flags(example["session"], example["resume"], example["brief"], example["model"])

    assert given == example["flags"], _TWINS
