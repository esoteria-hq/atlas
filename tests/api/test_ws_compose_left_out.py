"""A Compose draft to someone Left out on their Rolodex page is refused before it reaches the user,
and the refusal says how to change that only when the user is the one who left them out. The page's
reason, kept about "the user", is said to them."""

from typing import Literal

import pytest

from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI
from tests.left_out_pages import left_out, person

GMAIL = {"app": "Google Chrome", "title": "Inbox - Gmail", "url": "https://mail.google.com/"}
CHANGE_IT = "You can change it by telling Atlas to write to Dan again."


def _left_out(by: Literal["user", "them"], why: str | None) -> None:
    person("Dan Ortiz", "dan@acme.com")
    left_out("dan@acme.com", by=by, why=why or "")


def _answer(rpc: Rpc, fake_openai: FakeOpenAI) -> str:
    fake_openai.reply("Hi Dan, Thursday works for me.")
    rpc.call(
        "compose.submit",
        {"instruction": "reply to Dan Ortiz saying Thursday works", "screen": GMAIL},
    )
    return rpc.events_until_complete()[-1]["payload"]["text"]


def test_a_draft_to_someone_the_user_left_out_says_how_to_change_it(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    _left_out("user", None)

    answer = _answer(rpc, fake_openai)

    assert answer.startswith("Dan Ortiz is left out of every draft.")
    assert answer.endswith(f"Atlas won't draft to them. {CHANGE_IT}")
    assert "Thursday works" not in answer


@pytest.mark.parametrize("why", ["They asked not to be contacted.", None])
def test_a_draft_to_someone_who_asked_not_to_be_written_to_offers_no_change(
    rpc: Rpc, fake_openai: FakeOpenAI, why: str | None
) -> None:
    _left_out("them", why)

    answer = _answer(rpc, fake_openai)

    assert answer.startswith("Dan Ortiz is left out of every draft.")
    assert answer.endswith("Atlas won't draft to them.")
    assert "change it" not in answer
    assert why is None or why in answer


def test_the_reason_the_page_keeps_about_the_user_is_said_to_them(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    _left_out("user", "the user said not to email him")

    answer = _answer(rpc, fake_openai)

    assert answer == (
        "Dan Ortiz is left out of every draft. You said not to email him. Atlas won't draft to"
        f" them. {CHANGE_IT}"
    )
