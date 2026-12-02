"""Reading the replies to offered times: every reply since the offer is read each time a new one
comes, with whose agreement the time needs and who may choose for the group; only a clear pick
proposes the booking card. One guest's yes of two waits for the other; a hedge, a request for
other times, a split or an unreadable answer books nothing and says so on the offer's stuck card."""

import time
from datetime import datetime
from typing import Any

import pytest

from tests.api.rpc import Rpc, RpcError
from tests.api.test_calendar_offers import (
    ELENA,
    EVERY,
    WED_11,
    answer,
    next_run,
    offer,
    offered,
    proposed,
    reply,
    sent,
    waiting_kinds,
)
from tests.api.test_calendar_offers import app_options as app_options
from tests.api.test_calendar_offers import rep as rep
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, conversation
from tests.fakes.side_calls import is_offer_pick_call
from tests.waits import HANG_GUARD

type Json = dict[str, Any]

RAJ = "raj@contoso.com"


def reads(fake_openai: FakeOpenAI) -> list[str]:
    """What each read of the replies was sent, in order."""
    return [str(conversation(r)) for r in fake_openai.side_requests if is_offer_pick_call(r)]


def stuck_reasons(rpc: Rpc) -> list[str]:
    cards = rpc.call("execution.list")["cards"]
    return [card["stuck_reason"] for card in cards if card["stuck_reason"]]


def one_stuck_reason(rpc: Rpc) -> str:
    deadline = time.monotonic() + HANG_GUARD
    while not (reasons := stuck_reasons(rpc)):
        assert time.monotonic() < deadline, "no stuck card"
        time.sleep(0.02)
    [reason] = reasons
    return reason


def test_one_guests_yes_of_two_books_nothing_until_the_other_agrees_too(
    rpc: Rpc, clock: MovableClock, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    sent(rpc, offered(rpc, clock, guests=[ELENA, RAJ]))
    fake_openai.reply(
        answer("partial", "2", [(ELENA, "Wednesday works for me.")], [RAJ]),
        when=is_offer_pick_call,
    )
    reply(fake_google, "Wednesday works for me.")
    next_run(clock)
    assert waiting_kinds(rpc) == []
    assert stuck_reasons(rpc) == []

    fake_openai.reply(
        answer("picked", "2", [(ELENA, "Wednesday works for me."), (RAJ, "Same here.")]),
        when=is_offer_pick_call,
    )
    reply(fake_google, "Same here.", sender=f"Raj <{RAJ}>")
    clock.now += EVERY
    booking = proposed(rpc)

    assert datetime.fromisoformat(booking["calendar"]["start"]) == WED_11
    assert booking["calendar"]["attendees"] == [ELENA, RAJ]
    first, second = reads(fake_openai)
    assert ELENA in first and RAJ in first  # both must agree
    # Every reply since the offer, oldest first: Elena's yes is read again beside Raj's.
    assert second.index("Wednesday works for me.") < second.index("Same here.")


def test_a_pick_that_leaves_someone_who_must_agree_out_books_nothing(
    rpc: Rpc, clock: MovableClock, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    sent(rpc, offered(rpc, clock, guests=[ELENA, RAJ]))
    fake_openai.reply(
        answer("picked", "2", [(ELENA, "Wednesday works for me.")]), when=is_offer_pick_call
    )
    reply(fake_google, "Wednesday works for me.")

    next_run(clock)

    assert waiting_kinds(rpc) == []


def test_the_guest_named_to_decide_for_the_group_picks_for_everyone(
    rpc: Rpc, clock: MovableClock, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    sent(rpc, offered(rpc, clock, guests=[ELENA, RAJ], decides_for_group=ELENA))
    fake_openai.reply(
        answer("picked", "2", [(f"Elena <{ELENA}>", "Wednesday for both of us.")], [RAJ]),
        when=is_offer_pick_call,
    )
    reply(fake_google, "Wednesday for both of us.")
    clock.now += EVERY

    booking = proposed(rpc)

    assert datetime.fromisoformat(booking["calendar"]["start"]) == WED_11
    [read] = reads(fake_openai)
    assert f'decides_for_group: "{ELENA}"' in read


def test_whoever_decides_for_the_group_is_one_of_the_guests(rpc: Rpc) -> None:
    with pytest.raises(RpcError):
        offer(rpc, guests=[ELENA], decides_for_group=RAJ)

    assert waiting_kinds(rpc) == []


def test_a_later_thank_you_leaves_an_earlier_yes_standing_for_the_read(
    rpc: Rpc, clock: MovableClock, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    sent(rpc, offered(rpc, clock, guests=[ELENA, RAJ]))
    fake_openai.reply(
        answer("partial", "1", [(ELENA, "Tuesday is great.")], [RAJ]), when=is_offer_pick_call
    )
    reply(fake_google, "Tuesday is great.")
    next_run(clock)
    fake_openai.reply(
        answer("partial", "1", [(ELENA, "Tuesday is great.")], [RAJ]), when=is_offer_pick_call
    )
    reply(fake_google, "Thanks!")

    next_run(clock)

    assert "Tuesday is great." in reads(fake_openai)[1]
    assert waiting_kinds(rpc) == []


def test_a_hedged_answer_books_nothing_and_says_so_until_they_settle(
    rpc: Rpc, clock: MovableClock, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    sent(rpc, offered(rpc, clock))
    fake_openai.reply(
        answer("tentative", "2", [(ELENA, "Probably Wednesday, let me check.")], [ELENA]),
        when=is_offer_pick_call,
    )
    reply(fake_google, "Probably Wednesday, let me check.")
    next_run(clock)
    assert waiting_kinds(rpc) == []
    reason = one_stuck_reason(rpc)
    assert "Wed, Oct 14" in reason and "Probably Wednesday, let me check." in reason

    fake_openai.reply(
        answer("picked", "2", [(ELENA, "Confirmed, Wednesday.")]), when=is_offer_pick_call
    )
    reply(fake_google, "Confirmed, Wednesday.")
    clock.now += EVERY
    assert proposed(rpc)["kind"] == "calendar.change"
    assert stuck_reasons(rpc) == []


@pytest.mark.parametrize(
    ("status", "says"),
    [
        ("other_times", "asked for other times"),
        ("conflicting", "didn't settle on one"),
        ("none", "without picking one of the times"),
        ("unclear", "can't tell whether"),
    ],
)
def test_an_answer_that_settles_no_time_books_nothing_and_says_why(
    rpc: Rpc,
    clock: MovableClock,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    status: str,
    says: str,
) -> None:
    sent(rpc, offered(rpc, clock))
    fake_openai.reply(answer(status), when=is_offer_pick_call)
    reply(fake_google, "Hmm.")

    next_run(clock)

    assert waiting_kinds(rpc) == []
    assert says in one_stuck_reason(rpc)
