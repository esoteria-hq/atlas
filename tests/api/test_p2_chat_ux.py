"""P2-1 chat UX contracts: attachment-only prompt submissions."""

import pytest
from pydantic import ValidationError

from atlas.api.contracts.sessions import PromptSubmitParams


def test_prompt_submit_allows_empty_text_when_file_ids_are_attached() -> None:
    params = PromptSubmitParams(session_id="sess-1", text="", file_ids=["file-1"])
    assert params.text == ""
    assert params.file_ids == ["file-1"]


def test_prompt_submit_rejects_empty_text_without_files() -> None:
    with pytest.raises(ValidationError, match="Enter a message or attach a file"):
        PromptSubmitParams(session_id="sess-1", text="   ")
