"""Find a time never ends silently: a reply that picks no time, a picked time already past, a
thread Atlas can't read for a day and 14 days with no pick each make one stuck card for the offer,
saying what the rep can do; a later pick or a thread read again takes it off."""

import time
from datetime import timedelta
from typing import Any

from tests.api.rpc import Rpc
from tests.api.test_calendar_offers import (
    ELENA,
    EVERY,
    REP,
    TUE_10,
    WED_11,
    answer,
    block,
    next_run,
    offered,
    proposed,
    reply,
    sent,
)
from tests.api.test_calendar_offers import app_options as app_options
from tests.api.test_calendar_offers import rep as rep
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.side_calls import is_offer_pick_call
from tests.waits import HANG_GUARD

type Json = dict[str, Any]


def stuck_cards(rpc: Rpc) -> list[Json]:
    return [card for card in rpc.call("execution.list")["cards"] if card["stuck_reason"]]


def one_stuck_card(rpc: Rpc) -> Json:
    deadline = time.monotonic() + HANG_GUARD
    while not (cards := stuck_cards(rpc)):
        assert time.monotonic() < deadline, "no stuck card"
        time.sleep(0.02)
    [card] = cards
    assert card["title"] == "Find a time: Acme next steps"
    assert card["needs_you"] is True
    return card


def test_a_reply_that_picks_no_time_is_a_stuck_card_until_a_later_reply_picks(
    rpc: Rpc, clock: MovableClock, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    sent(rpc, offered(rpc, clock, title="Acme next steps"))
    fake_openai.reply(answer("none"), when=is_offer_pick_call)
    reply(fake_google, "Could we do next week instead?")
    next_run(clock)
    card = one_stuck_card(rpc)
    assert card["stuck_reason"] == (
        "elena@contoso.com replied without picking one of the times you offered. Read their"
        " reply and answer them, or offer new times from Find a time."
    )
    [notice] = rpc.call("notification.claim", {"device_id": "mac"})["notifications"]
    assert (notice["execution_id"], notice["kind"]) == (card["id"], "stuck")

    fake_openai.reply(
        answer("picked", "1", [(ELENA, "Fine, Tuesday then.")]), when=is_offer_pick_call
    )
    reply(fake_google, "Fine, Tuesday then.")
    clock.now += EVERY
    assert proposed(rpc)["kind"] == "calendar.change"
    assert stuck_cards(rpc) == []


def test_a_picked_time_already_past_is_a_stuck_card(
    rpc: Rpc, clock: MovableClock, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    sent(rpc, offered(rpc, clock, title="Acme next steps"))
    fake_openai.reply(answer("picked", "1", [(ELENA, "Tuesday works.")]), when=is_offer_pick_call)
    reply(fake_google, "Tuesday works.")
    clock.now = TUE_10 + timedelta(hours=1) - EVERY
    next_run(clock)
    assert one_stuck_card(rpc)["stuck_reason"] == (
        "elena@contoso.com picked Tue, Oct 13, 10:00 am to 10:30 am EDT, but that time has"
        " passed. Offer new times from Find a time."
    )


def test_fourteen_days_with_no_pick_is_a_stuck_card(
    rpc: Rpc, clock: MovableClock, fake_google: FakeGoogle
) -> None:
    later = [block(TUE_10 + timedelta(days=20)), block(WED_11 + timedelta(days=20))]
    sent(rpc, offered(rpc, clock, blocks=later, title="Acme next steps"))
    clock.now += timedelta(days=14)
    assert one_stuck_card(rpc)["stuck_reason"] == (
        "elena@contoso.com didn't pick one of the times you offered in 14 days, so Atlas stopped"
        " following the thread. Follow up, or offer new times from Find a time."
    )


def test_a_thread_unread_for_a_day_is_a_stuck_card_until_it_reads_again(
    rpc: Rpc, clock: MovableClock, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    later = [block(TUE_10 + timedelta(days=20)), block(WED_11 + timedelta(days=20))]
    sent(rpc, offered(rpc, clock, blocks=later, title="Acme next steps"))
    fake_google.refuse_gmail(REP, 500)
    next_run(clock)
    assert stuck_cards(rpc) == []
    clock.now += timedelta(days=1)
    next_run(clock)
    assert one_stuck_card(rpc)["stuck_reason"].startswith(
        "Atlas hasn't been able to read the thread with elena@contoso.com for a day"
    )

    fake_google.heal_gmail(REP)
    next_run(clock)
    assert stuck_cards(rpc) == []
