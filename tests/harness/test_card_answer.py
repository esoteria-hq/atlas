"""A run that ends on a Connect card with no words makes one more call for its answer, unless that
call couldn't be made or wouldn't be wanted."""

from atlas.harness import card_answer
from atlas.harness.prompt_text import ANSWER_BEFORE_THE_CARD


def test_a_card_with_no_words_is_owed_its_answer() -> None:
    assert card_answer.owed({"AskToConnect"}, " ", last_call=False, interrupted=False)


def test_no_answer_call_after_words_for_another_tool_on_the_last_call_or_once_interrupted() -> None:
    assert not card_answer.owed(
        {"AskToConnect"}, "It's in legal.", last_call=False, interrupted=False
    )
    assert not card_answer.owed({"AskUserQuestion"}, "", last_call=False, interrupted=False)
    # The quantum's last call is its checkpoint; a Stop or a correction takes the turn.
    assert not card_answer.owed({"AskToConnect"}, "", last_call=True, interrupted=False)
    assert not card_answer.owed({"AskToConnect"}, "", last_call=False, interrupted=True)


def test_only_the_answer_call_carries_the_request() -> None:
    assert card_answer.request(True) == ANSWER_BEFORE_THE_CARD
    assert card_answer.request(False) is None
