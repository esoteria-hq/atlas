"""A Wake-up and an Open item's check are told to open the runs an item's Work so far line names
with ReadTranscript before redoing them."""

import pytest

from tests.harness.test_prompt import prompt

TOLD = "open it with ReadTranscript before you redo that work"


@pytest.mark.parametrize("run", ["wake_up", "open_item_check"])
def test_work_nobody_asked_for_is_told_to_open_the_earlier_runs(run: str) -> None:
    text = prompt(run)

    assert "Work so far line" in text
    assert text.count(TOLD) == 1


@pytest.mark.parametrize("run", ["wake_up", "open_item_check"])
def test_a_run_without_read_transcript_is_not_told(run: str) -> None:
    text = prompt(run, without=["ReadTranscript"])

    assert TOLD not in text and "Work so far" not in text


def test_the_users_chat_is_not_told() -> None:
    assert TOLD not in prompt("chat")
