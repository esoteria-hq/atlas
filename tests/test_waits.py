"""A test's wait returns what it found, and a wait that never ends names what it waited for."""

import pytest

from tests import waits
from tests.waits import until


def test_until_returns_what_the_check_found() -> None:
    seen = iter([None, [], ["the card"]])

    assert until(lambda: next(seen)) == ["the card"]


def test_a_wait_that_never_ends_names_its_condition_and_where_it_is(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(waits, "HANG_GUARD", 0.1)
    cards: list[str] = []

    with pytest.raises(AssertionError) as failed:
        until(lambda: "sent" in cards)

    assert 'until(lambda: "sent" in cards)' in str(failed.value)
    assert "tests/test_waits.py:" in str(failed.value)


def test_a_named_check_that_never_holds_is_named(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(waits, "HANG_GUARD", 0.1)

    def the_draft_is_sent() -> bool:
        return False

    with pytest.raises(AssertionError, match="the_draft_is_sent"):
        until(the_draft_is_sent)
