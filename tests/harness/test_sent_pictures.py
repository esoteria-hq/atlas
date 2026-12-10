"""The pictures kept for each session's messages stay within their budget, the session used least
recently forgetting its own first."""

import pytest

from atlas.harness import sent_pictures
from atlas.pictures import Picture


def _picture(size: int) -> Picture:
    return Picture(media_type="image/jpeg", data="A" * size)


def test_past_the_budget_the_session_used_least_recently_forgets_its_pictures(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sent_pictures, "BUDGET", 250)
    sent_pictures.remember("compose", 1, [_picture(100)])
    sent_pictures.remember("chat", 7, [_picture(100)])
    assert sent_pictures.of("compose") == {1: (_picture(100),)}

    sent_pictures.remember("compose", 2, [_picture(100)])

    assert sent_pictures.of("chat") == {}
    assert sent_pictures.of("compose") == {1: (_picture(100),), 2: (_picture(100),)}


def test_a_picture_over_the_whole_budget_is_not_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sent_pictures, "BUDGET", 50)

    sent_pictures.remember("compose", 1, [_picture(100)])

    assert sent_pictures.of("compose") == {}


def test_past_the_budget_in_one_session_evicts_oldest_messages_and_keeps_the_newest(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sent_pictures, "BUDGET", 250)
    sent_pictures.remember("compose", 1, [_picture(100)])
    sent_pictures.remember("compose", 2, [_picture(100)])

    sent_pictures.remember("compose", 3, [_picture(100)])

    assert sent_pictures.of("compose") == {
        2: (_picture(100),),
        3: (_picture(100),),
    }


def test_an_oversized_new_message_is_dropped_without_wiping_prior_messages(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sent_pictures, "BUDGET", 150)
    sent_pictures.remember("compose", 1, [_picture(100)])

    sent_pictures.remember("compose", 2, [_picture(200)])

    assert sent_pictures.of("compose") == {1: (_picture(100),)}


def test_a_deleted_session_forgets_its_pictures() -> None:
    sent_pictures.remember("chat", 3, [_picture(10)])

    sent_pictures.forget("chat")

    assert sent_pictures.of("chat") == {}
