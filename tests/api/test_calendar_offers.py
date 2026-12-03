"""Find a time's "Offer these times" drafts the offering email as a card on Approvals through the
engine (calendar.offer), every time; once it went, the engine's `calendar.offers` job reads the
replies on its thread, and when a guest picks one of the times a card to book it with a call link
waits on Approvals. It never books on its own, books once, and stops after 14 days. A meeting's
"Send the link" drafts the email with its join link as a card (calendar.send_link)."""

import time
from collections.abc import Sequence
from contextlib import closing
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config
from atlas.store.db import connect
from atlas.store.offers import RESTING
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc, RpcError
from tests.api.slack_cards import updates_until_settled
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, conversation
from tests.fakes.google_calendar import Event
from tests.fakes.google_data import Mail
from tests.fakes.side_calls import is_offer_email_call, is_offer_pick_call
from tests.left_out_pages import left_out
from tests.store.rolodex_page_records import keep, person
from tests.waits import HANG_GUARD

type Json = dict[str, Any]

REP = "rep@example.com"
ELENA = "elena@contoso.com"
TUE_10 = datetime(2026, 10, 13, 14, tzinfo=UTC)  # 10:00 am in New York
WED_11 = datetime(2026, 10, 14, 15, tzinfo=UTC)  # 11:00 am in New York
EVERY = timedelta(minutes=15)


@pytest.fixture
def app_options() -> dict[str, Any]:
    # The engine looks for its due jobs every hundredth of a second; the clock says when.
    return {"run_briefs": False, "look_every": 0.01}


@pytest.fixture(autouse=True)
def rep(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> str:
    config.save_rep_timezone("America/New_York")
    return connect_google(rpc, browser, fake_google, REP, name="Rowan Holland")  # allow-word: rep


def block(start: datetime, minutes: int = 30) -> Json:
    return {"start": start.isoformat(), "end": (start + timedelta(minutes=minutes)).isoformat()}


def answer(
    status: str,
    pick: str | None = None,
    agreed: Sequence[tuple[str, str]] = (),
    waiting_on: Sequence[str] = (),
) -> Json:
    """The reply reader's answer, as the side call gives it."""
    return {
        "status": status,
        "pick": pick,
        "agreed": [{"who": who, "quote": quote} for who, quote in agreed],
        "waiting_on": list(waiting_on),
    }


def offer(rpc: Rpc, **more: Any) -> Json:
    params = {"guests": [ELENA], "blocks": [block(TUE_10), block(WED_11)], "duration_minutes": 30}
    return rpc.call("calendar.offer", {**params, **more})


def offered(rpc: Rpc, clock: MovableClock, **more: Any) -> Json:
    """The offering card, once the job's first run, which the offer made due, has finished: what
    the test does next (approve, dismiss, a reply) lands after it, never racing it."""
    card = offer(rpc, **more)["card"]
    settled(clock)
    return card


def proposed(rpc: Rpc) -> Json:
    """The next card proposed to every client."""
    while (event := rpc.event())["type"] != "approval.request":
        pass
    return event["payload"]["card"]


def sent(rpc: Rpc, card: Json) -> Json:
    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
    return updates_until_settled(rpc)[-1]


def reply(fake_google: FakeGoogle, words: str, *, sender: str = f"Elena <{ELENA}>") -> None:
    """The guest answers the offer in its thread."""
    thread = fake_google.mailbox(REP).mail[-1].thread_id
    fake_google.mailbox(REP).add(
        Mail(thread, sender=sender, subject="Re: Times for a 30-minute call", text=words, to=REP)
    )


def job() -> tuple[int, float, float | None]:
    """The offers job's finished runs, when it runs next and until when a run holds it."""
    with closing(connect()) as database:
        (runs,) = database.execute(
            "SELECT count(*) FROM job_runs WHERE job_id = 'calendar.offers' AND status = 'ok'"
        ).fetchone()
        next_at, lease = database.execute(
            "SELECT next_run_at, lease_until FROM jobs WHERE id = 'calendar.offers'"
        ).fetchone()
        return int(runs), float(next_at), lease


def settled(clock: MovableClock) -> int:
    """Waits until no run of the job is going or due; its finished runs."""
    deadline = time.monotonic() + HANG_GUARD
    while True:
        runs, next_at, lease = job()
        if lease is None and next_at > clock.now.timestamp():
            return runs
        assert time.monotonic() < deadline, "the offers job didn't settle"


def following(clock: MovableClock) -> None:
    """Waits until the job follows an open offer (a sent offer wakes it in the background, so it
    may still be resting just after the send)."""
    deadline = time.monotonic() + HANG_GUARD
    settled(clock)
    while job()[1] == RESTING:
        assert time.monotonic() < deadline, "the offers job never followed the offer"
        settled(clock)


def ran_since(at: float) -> bool:
    """Whether a run of the job that started at `at` or later has finished."""
    with closing(connect()) as database:
        (runs,) = database.execute(
            "SELECT count(*) FROM job_runs WHERE job_id = 'calendar.offers' AND status = 'ok'"
            " AND started_at >= ?",
            (at,),
        ).fetchone()
        return int(runs) > 0


def next_run(clock: MovableClock) -> None:
    """The job's next run comes due, and runs: a run that started once the clock moved, not one
    that a wake had started before (counting runs raced with those)."""
    following(clock)
    clock.now += EVERY
    due = clock.now.timestamp()
    deadline = time.monotonic() + HANG_GUARD
    while not ran_since(due):
        assert time.monotonic() < deadline, "the offers job's next run never came"
    settled(clock)


def resting(clock: MovableClock) -> bool:
    """The job waits for a new offer, with none open to follow."""
    settled(clock)
    return job()[1] == RESTING


def comes_to_rest(clock: MovableClock) -> bool:
    """Waits until the job rests (its next run of the dismissed offer ends it); whether it did.
    It counts no runs: a run may already have started when the clock moved."""
    deadline = time.monotonic() + HANG_GUARD
    while not resting(clock):
        if time.monotonic() >= deadline:
            return False
    return True


def waiting_kinds(rpc: Rpc) -> list[str]:
    return [card["kind"] for card in rpc.call("approval.list")["cards"]]


def test_offering_times_drafts_the_email_as_a_card_with_each_time_on_the_reps_clock(
    rpc: Rpc,
) -> None:
    answer = offer(rpc)

    card = answer["card"]
    assert (card["kind"], card["status"], card["account"]) == ("email.send", "pending", REP)
    email = card["email"]
    assert email["to"] == [ELENA]
    assert email["subject"] == "Times for a 30-minute call"
    assert "- Tue, Oct 13, 10:00 am to 10:30 am EDT\n" in email["body"]
    assert "- Wed, Oct 14, 11:00 am to 11:30 am EDT\n" in email["body"]
    assert email["body"].endswith("Best,\nRowan")
    assert proposed(rpc)["id"] == card["id"]
    assert waiting_kinds(rpc) == ["email.send"]


def test_a_keyed_offer_is_answered_before_its_card_is_proposed(rpc: Rpc) -> None:
    # Fix brief 2026-11-16 (item 6): under its request key the card's approval.request went first.
    params = {"guests": [ELENA], "blocks": [block(TUE_10), block(WED_11)], "duration_minutes": 30}
    rpc.received()

    asked = rpc.send("calendar.offer", {**params, "request_key": "offer-1"})

    answer = rpc.frame()
    assert answer.get("id") == asked
    assert proposed(rpc)["id"] == answer["result"]["card"]["id"]


def test_a_keyed_send_the_link_is_answered_before_its_card_is_proposed(
    rpc: Rpc, fake_google: FakeGoogle
) -> None:
    calendar = fake_google.calendar(REP)  # allow-word: rep - the file's existing account name
    calendar.add(
        Event(
            "e1",
            "Acme demo",
            TUE_10,
            TUE_10 + timedelta(hours=1),
            meet_link="https://meet.google.com/abc-defg-hij",
        )
    )
    listing = rpc.call(
        "calendar.list", {"start": "2026-10-12T00:00:00Z", "end": "2026-10-17T00:00:00Z"}
    )
    meeting_id = listing["meetings"][0]["id"]
    rpc.received()

    asked = rpc.send(
        "calendar.send_link",
        {"meeting_id": meeting_id, "people": ["raj@acme.com"], "request_key": "link-1"},
    )

    answer = rpc.frame()
    assert answer.get("id") == asked
    assert proposed(rpc)["id"] == answer["result"]["card"]["id"]


def test_the_side_call_writes_the_words_around_the_times_in_the_reps_voice(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    written = (
        "Hi Elena,\n\nGreat speaking today. Could you do one of these?\n\n"
        "Tue, Oct 13, 10:00 am to 10:30 am EDT\nWed, Oct 14, 11:00 am to 11:30 am EDT\n\nRowan"
    )
    fake_openai.reply({"subject": "Next step", "body": written}, when=is_offer_email_call)

    email = offer(rpc, note="Great speaking today.")["card"]["email"]

    assert (email["subject"], email["body"]) == ("Next step", written)
    [asked] = [r for r in fake_openai.side_requests if is_offer_email_call(r)]
    said = str(conversation(asked))
    assert "The user's note: Great speaking today." in said
    assert "The user: Rowan Holland" in said


def test_a_written_email_that_drops_a_time_gives_way_to_the_plain_draft(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply(
        {"subject": "Next step", "body": "Does Tuesday at 10 work?"}, when=is_offer_email_call
    )

    email = offer(rpc)["card"]["email"]

    assert email["subject"] == "Times for a 30-minute call"
    assert "- Wed, Oct 14, 11:00 am to 11:30 am EDT" in email["body"]


def test_when_the_guest_picks_a_time_a_card_to_book_it_with_a_call_link_waits(
    rpc: Rpc, clock: MovableClock, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    card = offered(rpc, clock, title="Acme next steps")
    assert sent(rpc, card)["status"] == "sent"
    fake_openai.reply(
        answer("picked", "2", [(ELENA, "Wednesday works for me.")]), when=is_offer_pick_call
    )
    reply(fake_google, "Wednesday works for me.")

    clock.now += EVERY
    booking = proposed(rpc)

    assert booking["kind"] == "calendar.change"
    assert booking["status"] == "pending"
    assert booking["summary"] == (
        f"Invite {ELENA}: Acme next steps, Wed, Oct 14, 11:00 am to 11:30 am EDT (the time"
        f" {ELENA} picked)"
    )
    change = booking["calendar"]
    assert change["action"] == "create"
    assert change["title"] == "Acme next steps"
    assert datetime.fromisoformat(change["start"]) == WED_11
    assert datetime.fromisoformat(change["end"]) == WED_11 + timedelta(minutes=30)
    assert change["attendees"] == [ELENA]
    assert change["conference"] is True
    assert change["zone"] == "America/New_York"
    [read] = [r for r in fake_openai.side_requests if is_offer_pick_call(r)]
    assert "Wednesday works for me." in str(conversation(read))
    # Nothing is on the calendar until the rep's yes.
    assert fake_google.calendar(REP).events == []

    rpc.call("approval.decide", {"approval_id": booking["id"], "decision": "approve"})
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    [event] = fake_google.calendar(REP).events
    assert event.title == "Acme next steps"


def test_it_books_once_and_never_before_the_email_went(
    rpc: Rpc, clock: MovableClock, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    card = offered(rpc, clock)
    next_run(clock)
    assert waiting_kinds(rpc) == ["email.send"]

    sent(rpc, card)
    fake_openai.reply(
        answer("picked", "1", [(ELENA, "Tuesday is great.")]), when=is_offer_pick_call
    )
    reply(fake_google, "Tuesday is great.")
    clock.now += EVERY
    proposed(rpc)

    # Booked once: the offer is no longer followed, so a later reply is never read.
    assert resting(clock)
    assert waiting_kinds(rpc) == ["calendar.change"]
    assert len([r for r in fake_openai.side_requests if is_offer_pick_call(r)]) == 1


def test_a_reply_that_picks_no_time_books_nothing_and_is_read_again_beside_the_next(
    rpc: Rpc, clock: MovableClock, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    sent(rpc, offered(rpc, clock))
    fake_openai.reply(answer("other_times"), when=is_offer_pick_call)
    reply(fake_google, "Could we do next week instead?")
    next_run(clock)
    next_run(clock)
    assert waiting_kinds(rpc) == []

    fake_openai.reply(
        answer("picked", "1", [(ELENA, "Fine, Tuesday then.")]), when=is_offer_pick_call
    )
    reply(fake_google, "Fine, Tuesday then.")
    clock.now += EVERY
    booking = proposed(rpc)

    assert datetime.fromisoformat(booking["calendar"]["start"]) == TUE_10
    # Read once while nothing new came, then again with every reply since the offer.
    [_, second] = [str(conversation(r)) for r in fake_openai.side_requests if is_offer_pick_call(r)]
    assert second.index("next week instead") < second.index("Fine, Tuesday then.")


def test_the_reps_own_mail_on_the_thread_is_no_reply(
    rpc: Rpc, clock: MovableClock, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    sent(rpc, offered(rpc, clock))
    reply(fake_google, "Following up on these times.", sender=f"Rowan <{REP}>")  # allow-word: rep

    next_run(clock)

    assert [r for r in fake_openai.side_requests if is_offer_pick_call(r)] == []


def test_an_offer_is_followed_for_fourteen_days(
    rpc: Rpc, clock: MovableClock, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    later = [block(TUE_10 + timedelta(days=20)), block(WED_11 + timedelta(days=20))]
    sent(rpc, offered(rpc, clock, blocks=later))
    reply(fake_google, "Tuesday works.")
    fake_openai.reply(answer("picked", "1", [(ELENA, "Tuesday works.")]), when=is_offer_pick_call)

    clock.now += timedelta(days=14)

    assert resting(clock)
    assert waiting_kinds(rpc) == []
    assert [r for r in fake_openai.side_requests if is_offer_pick_call(r)] == []


def test_a_dismissed_offer_is_never_followed(
    rpc: Rpc, clock: MovableClock, fake_openai: FakeOpenAI
) -> None:
    card = offered(rpc, clock)
    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "dismiss"})

    clock.now += EVERY

    assert comes_to_rest(clock)
    assert [r for r in fake_openai.side_requests if is_offer_pick_call(r)] == []


@pytest.mark.parametrize(
    "more",
    [
        {"blocks": [block(datetime(2026, 10, 9, 14, tzinfo=UTC)), block(WED_11)]},
        {"blocks": [block(TUE_10)]},
        {"guests": ["not an address"]},
        {"guests": [f"guest{n}@acme.com" for n in range(11)]},
    ],
)
def test_a_time_already_past_or_an_offer_outside_its_bounds_is_refused(
    rpc: Rpc, more: Json
) -> None:
    with pytest.raises(RpcError):
        offer(rpc, **more)

    assert waiting_kinds(rpc) == []


def test_offering_times_to_someone_left_out_is_refused_saying_who_and_why(rpc: Rpc) -> None:
    left_out(ELENA, by="them", why="Asked us to stop", name="Elena Ruiz")

    with pytest.raises(RpcError) as refused:
        offer(rpc)

    assert refused.value.message == (
        "Atlas leaves Elena Ruiz (elena@contoso.com) out of every draft: they asked not to be"
        " written to (Asked us to stop)."
    )
    assert waiting_kinds(rpc) == []


def test_offering_times_to_someone_the_user_left_out_says_their_reason_to_them(rpc: Rpc) -> None:
    left_out(ELENA, by="user", why="the user said she left Contoso", name="Elena Ruiz")

    with pytest.raises(RpcError) as refused:
        offer(rpc)

    assert refused.value.message == (
        "Atlas leaves Elena Ruiz (elena@contoso.com) out of every draft: you asked it to (you said"
        " she left Contoso). You can lift it by telling Atlas to write to them again."
    )
    assert waiting_kinds(rpc) == []


def test_send_the_link_drafts_the_email_with_the_meetings_join_link(
    rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.calendar(REP).add(
        Event(
            "e1",
            "Acme demo",
            TUE_10,
            TUE_10 + timedelta(hours=1),
            meet_link="https://meet.google.com/abc-defg-hij",
        )
    )
    listing = rpc.call(
        "calendar.list", {"start": "2026-10-12T00:00:00Z", "end": "2026-10-17T00:00:00Z"}
    )
    meeting_id = listing["meetings"][0]["id"]

    card = rpc.call("calendar.send_link", {"meeting_id": meeting_id, "people": ["raj@acme.com"]})[
        "card"
    ]

    assert card["kind"] == "email.send"
    assert card["email"]["to"] == ["raj@acme.com"]
    assert card["email"]["subject"] == "Link for Acme demo"
    assert (
        "Here's the link for Acme demo, Tue, Oct 13, 10:00 am to 11:00 am EDT:\n"
        "https://meet.google.com/abc-defg-hij" in card["email"]["body"]
    )
    assert proposed(rpc)["id"] == card["id"]


def test_send_the_link_is_refused_for_a_meeting_with_no_link(
    rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.calendar(REP).add(Event("e1", "Desk time", TUE_10, TUE_10 + timedelta(hours=1)))
    listing = rpc.call(
        "calendar.list", {"start": "2026-10-12T00:00:00Z", "end": "2026-10-17T00:00:00Z"}
    )

    with pytest.raises(RpcError, match="has no call link"):
        rpc.call(
            "calendar.send_link",
            {"meeting_id": listing["meetings"][0]["id"], "people": ["raj@acme.com"]},
        )


def test_the_draft_greets_each_guest_by_the_first_name_on_their_rolodex_page(rpc: Rpc) -> None:
    keep(person("Elena Ruiz", ELENA))

    assert offer(rpc)["card"]["email"]["body"].startswith("Hi Elena,\n\n")
    assert offer(rpc, guests=["raj@acme.com"])["card"]["email"]["body"].startswith("Hi,\n\n")


def test_a_guest_left_out_by_their_page_gets_no_offer(rpc: Rpc) -> None:
    left = {"by": "them", "source": "raw/2026/10/gm-1.md", "why": "asked to stop"}
    keep(person("Elena Ruiz", ELENA, left_out=left))

    with pytest.raises(RpcError, match=r"leaves Elena Ruiz \(elena@contoso.com\) out"):
        offer(rpc)

    assert waiting_kinds(rpc) == []


def test_the_offer_asks_the_guest_who_picks_the_time_to_pick_for_everyone(rpc: Rpc) -> None:
    keep(person("Elena Ruiz", ELENA))

    email = offer(rpc, guests=[ELENA, "raj@acme.com"], decides_for_group=ELENA)["card"]["email"]

    assert "Elena, please pick the one that suits everyone" in email["body"]
    assert "Reply with the one that suits you" not in email["body"]


def test_the_side_call_is_told_who_picks_and_an_email_that_never_says_gives_way(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    keep(person("Elena Ruiz", ELENA))
    silent = (
        "Hi both,\n\nCould one of these work?\n\n"
        "Tue, Oct 13, 10:00 am to 10:30 am EDT\nWed, Oct 14, 11:00 am to 11:30 am EDT\n\nRowan"
    )
    fake_openai.reply({"subject": "Next step", "body": silent}, when=is_offer_email_call)

    email = offer(rpc, guests=[ELENA, "raj@acme.com"], decides_for_group=ELENA)["card"]["email"]

    [asked] = [r for r in fake_openai.side_requests if is_offer_email_call(r)]
    assert f"Who picks the time for everyone: Elena <{ELENA}>" in str(conversation(asked))
    assert email["subject"] == "Times for a 30-minute call"
    assert "Elena, please pick the one that suits everyone" in email["body"]
