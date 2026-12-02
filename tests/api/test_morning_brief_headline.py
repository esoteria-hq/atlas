"""A morning brief is headed by what the day is about
(.scratch/home-today-output/issues/11): its run gives a one-line headline with the card's worth,
kept as the brief's title; a brief written before, titled only by its kind, keeps it for the card
to head by its day, and a meeting's brief keeps its meeting's name. Every card's line ends at the
end of a sentence, else at a whole word with "…", never mid-word."""

from datetime import UTC, datetime
from typing import Any

import pytest

from atlas import config
from tests.api.document_records import brief
from tests.api.rpc import Rpc
from tests.api.test_atlas_card_contract import refusals
from tests.api.test_brief_cards import brief_for_the_acme_review
from tests.api.test_briefs import wait_documents
from tests.api.test_ws_card_worth import connected as connected
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, prompt_sent

HEADLINE = "Answer Akash's five questions before the 7 pm call"
WHY = "Akash's answers decide whether the pilot goes ahead."
BODY = "# First move\n\nAnswer Akash's questions before the 7 pm call."
MADE = datetime(2026, 11, 4, 6, 0, tzinfo=UTC)


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": True}


def test_a_morning_briefs_run_gives_its_headline_which_heads_it(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    config.save_rep_timezone("Asia/Kolkata")
    fake_openai.reply(
        ToolCall(
            "SetBriefCategory",
            {"category": "answer", "reason": WHY, "headline": f"  {HEADLINE}\n"},
        )
    )
    fake_openai.reply(BODY)

    rpc.call("brief.generate", {"kind": "morning"})
    (document,) = wait_documents(rpc, 1)

    assert refusals(fake_openai) == []
    assert (document["kind"], document["title"]) == ("morning", HEADLINE)
    opened = rpc.call("document.get", {"id": document["id"]})["document"]
    assert opened["title"] == HEADLINE
    # Asked once, in a sentence, of the morning brief.
    instructions = prompt_sent(fake_openai.requests[0])
    assert "one line on what today is about" in instructions


def test_a_morning_brief_written_without_a_headline_keeps_its_kind_for_its_day(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    config.save_rep_timezone("Asia/Kolkata")
    fake_openai.reply(ToolCall("SetBriefCategory", {"category": "answer", "reason": WHY}))
    fake_openai.reply(BODY)

    rpc.call("brief.generate", {"kind": "morning"})
    (document,) = wait_documents(rpc, 1)

    assert document["title"] == "Morning brief"


@pytest.mark.parametrize(
    "stale",
    [
        "Two renewals need you before noon",
        "Call Acme this morning, before their board meets",
        "Finish the Globex quote tonight",
    ],
)
def test_a_headline_names_a_clock_time_never_a_time_of_day_that_passes(
    rpc: Rpc, fake_openai: FakeOpenAI, stale: str
) -> None:
    config.save_rep_timezone("Asia/Kolkata")
    fake_openai.reply(
        ToolCall("SetBriefCategory", {"category": "answer", "reason": WHY, "headline": stale})
    )
    fake_openai.reply(
        ToolCall(
            "SetBriefCategory",
            {"category": "answer", "reason": WHY, "headline": "Two renewals need you by 12:00"},
        )
    )
    fake_openai.reply(BODY)

    rpc.call("brief.generate", {"kind": "morning"})
    (document,) = wait_documents(rpc, 1)

    # The brief stays on Home all day, so it names the hour, as Grok Bot writes times.
    [refused] = refusals(fake_openai)
    assert "clock time" in refused and "12:00" in refused
    assert document["title"] == "Two renewals need you by 12:00"
    assert "never as" in prompt_sent(fake_openai.requests[0])


def test_a_meeting_brief_keeps_its_meetings_name_and_is_refused_a_headline(
    rpc: Rpc, fake_google: FakeGoogle, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    fake_openai.reply(
        ToolCall("SetBriefCategory", {"category": "grow", "reason": WHY, "headline": HEADLINE})
    )
    fake_openai.reply("Preparation for the Acme pilot review.")

    card = brief_for_the_acme_review(rpc, fake_google, clock)

    [refused] = refusals(fake_openai)
    assert "meeting" in refused
    # Refused whole: nothing of the call is kept.
    assert card["category"] == "answer"
    [document] = rpc.call("document.list")["documents"]
    assert document["title"] == "Acme pilot review"


LONG_SENTENCES = (
    "Akash asked five questions about the pilot's security review on Monday. "
    "He wants answers on data residency, single sign-on, audit logs and the retention window, "
    "and he asked on 1 November for the signed order form."
)
ONE_LONG_SENTENCE = (
    "Akash asked about data residency, single sign-on, audit logs, the retention window, the "
    "renewal date, the support tier, the onboarding plan, the success criteria and the signed "
    "order form before tonight's call"
)


def test_every_cards_line_ends_at_a_sentence_else_a_whole_word(
    rpc: Rpc, clock: MovableClock
) -> None:
    clock.now = MADE
    sentences = brief("morning", for_date="2026-11-04", at=MADE, body=LONG_SENTENCES)
    one = brief("post", for_date="2026-11-04", at=MADE, title="Acme", body=ONE_LONG_SENTENCE)
    short = brief("pre", for_date="2026-11-04", at=MADE, title="Globex", body="Globex is ready.")

    shown = {d["id"]: d["preview"] for d in rpc.call("document.list")["documents"]}

    assert shown[sentences] == (
        "Akash asked five questions about the pilot's security review on Monday."
    )
    assert shown[one] == (
        "Akash asked about data residency, single sign-on, audit logs, the retention window, the "
        "renewal date, the support tier, the onboarding plan, the success criteria and the signed…"
    )
    assert shown[short] == "Globex is ready."


def test_a_cards_line_never_ends_at_a_titles_or_an_abbreviations_full_stop(
    rpc: Rpc, clock: MovableClock
) -> None:
    clock.now = MADE
    body = (
        "Akash wants the security review settled this week. He asked to meet Mr. Patel and "
        "J. Okafor of Acme Inc. with their whole buying committee about data residency, single "
        "sign-on, audit logs and the retention window before Friday's call."
    )
    met = brief("post", for_date="2026-11-04", at=MADE, title="Acme", body=body)

    [shown] = [d for d in rpc.call("document.list")["documents"] if d["id"] == met]

    assert shown["preview"] == "Akash wants the security review settled this week."
