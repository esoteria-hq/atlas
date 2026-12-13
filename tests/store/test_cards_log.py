"""The Cards log: one line per thing Atlas brought on its own and what became of it, and the
weekly number counted from those lines."""

from contextlib import closing

import pytest

from atlas.store import (
    approvals,
    card_dismissals,
    card_expiry,
    card_moments,
    cards_log,
    execution_attention,
    execution_cards,
    failed_cards,
    notifications,
)
from atlas.store.db import connect
from tests.store.cards_log_records import (
    DAY,
    HOUR,
    NOW,
    answered,
    asks,
    asleep,
    change,
    draft,
    ended,
    finding,
    result,
    routine_run,
    seen,
    send_failed,
    sent,
    users_chat,
    users_reply,
    wake_up,
)


def log(*, until: float = NOW + 2 * DAY) -> list[cards_log.Line]:
    with closing(connect()) as database:
        return cards_log.lines(database, NOW - DAY, until)


def line_of(card_id: str, *, until: float = NOW + 2 * DAY) -> cards_log.Line:
    [found] = [line for line in log(until=until) if line.card_id == card_id]
    return found


def test_a_finding_seen_then_left_teaches_and_one_never_seen_does_not() -> None:
    looked_at = wake_up("pricing")
    finding(looked_at)
    seen(looked_at, "atlas", at=NOW + 60)
    missed_it = wake_up("renewal")
    finding(missed_it)

    left = line_of(looked_at)
    assert (left.shown_as, left.fate, left.seen_at) == ("finding", "seen and left", NOW + 60)
    assert (left.started.kind, left.started.app, left.started.sender, left.started.thread) == (
        "event",
        "mail.changed",
        "dana@globex.com",
        "pricing",
    )
    assert line_of(missed_it).fate == "never seen"
    assert line_of(missed_it, until=NOW + HOUR).fate == "waiting"
    assert line_of(looked_at, until=NOW + HOUR).fate == "waiting", "still on Home"


def test_a_draft_sent_as_written_counts_its_time_to_decide_and_the_reply_after() -> None:
    work = wake_up("pricing")
    card = draft(work)
    seen(card, "approval", at=NOW + 60)
    sent(card, at=NOW + 360)
    change_on_thread = NOW + 3 * DAY

    before_reply = line_of(card, until=NOW + 2 * DAY)
    assert (before_reply.fate, before_reply.after) == ("acted as written", "no reply yet")
    assert before_reply.seconds_to_decide == 300
    assert before_reply.edited is None
    assert before_reply.kind == "email.send"

    change("pricing", at=change_on_thread)
    assert line_of(card, until=NOW + 4 * DAY).after == "reply came"


def test_a_draft_sent_after_edits_says_how_much_changed_and_never_the_words() -> None:
    card = draft(wake_up("pricing"))
    sent(card, at=NOW + 60, body="Hi Dana,\n\nPricing attached. Call me Thursday?\n\nRowan")

    edited = line_of(card)
    assert edited.fate == "acted after edits"
    assert edited.edited is not None and 0 < edited.edited < 1
    assert "Thursday" not in repr(edited)


def test_a_drafts_tag_is_its_works_only_once_atlas_chose_one() -> None:
    work = wake_up("pricing")
    card = draft(work)

    assert line_of(card).tag is None, "its work chose no Grow, Save or Answer"
    with closing(connect()) as database:
        execution_cards.categorize(database, work, "grow", "Dana's renewal adds seats.")
    assert line_of(card).tag == "grow"


def test_the_users_no_is_dismissed_and_a_failed_send_is_failed() -> None:
    declined = draft(wake_up("pricing"))
    with closing(connect()) as database:
        approvals.dismiss(database, declined, now=NOW + 60, by="pressed")
        database.commit()
    failing = draft(wake_up("renewal"))
    send_failed(failing, at=NOW + 60)

    assert line_of(declined).fate == "dismissed"
    assert line_of(failing).fate == "failed"


def test_a_dismissed_draft_carries_the_reason_the_user_gave_and_the_numbers_count_it() -> None:
    declined = draft(wake_up("pricing"))
    no_reason = draft(wake_up("renewal"))
    with closing(connect()) as database:
        for card_id in (declined, no_reason):
            approvals.dismiss(database, card_id, now=NOW + 60, by="pressed")
            card_dismissals.record(database, card_id, "approval", "Reply", now=NOW + 60)
        card_dismissals.give_reason(database, declined, "not_useful")
        database.commit()

    assert line_of(declined).reason == "not_useful"
    assert line_of(no_reason).reason is None
    counted = cards_log.numbers(log(until=NOW + 2 * DAY), days=1)
    assert counted.dismissed_by_reason == {"not_useful": 1, "": 1}


def test_a_failed_card_the_user_dismissed_stays_failed_and_carries_their_reason() -> None:
    failing = draft(wake_up("renewal"))
    send_failed(failing, at=NOW + 60)
    with closing(connect()) as database:
        failed_cards.dismiss(database, failing, NOW + 120)
        card_dismissals.give_reason(database, failing, "wrong_time")
        database.commit()

    assert (line_of(failing).fate, line_of(failing).reason) == ("failed", "wrong_time")
    counted = cards_log.numbers(log(until=NOW + 2 * DAY), days=1)
    assert counted.dismissed_by_reason == {}


def test_a_question_answered_and_one_set_aside() -> None:
    answering = wake_up("pricing")
    asks(answering)
    seen(answering, "atlas", at=NOW + 30)
    answered(answering, at=NOW + 90)
    aside = wake_up("renewal")
    asks(aside)
    with closing(connect()) as database:
        execution_attention.not_now(database, aside, NOW + 3 * DAY)

    done = line_of(answering)
    assert (done.shown_as, done.fate, done.seconds_to_decide) == ("question", "answered", 60)
    assert line_of(aside).fate == "set aside"


def test_a_card_the_user_answered_in_gmail_is_handled_elsewhere() -> None:
    work = wake_up("pricing")
    card = draft(work)
    users_reply("pricing", NOW + HOUR)
    with closing(connect()) as database:
        assert execution_cards.withdraw_if_moved_on(database, work, NOW + 2 * HOUR)
        approvals.dismiss(database, card, now=NOW + 2 * HOUR)
        database.commit()

    assert line_of(card).fate == "handled elsewhere"


def test_a_card_atlas_withdrew_for_its_own_reason_is_withdrawn_by_atlas() -> None:
    work = wake_up("pricing")
    finding(work)
    with closing(connect()) as database:
        execution_attention.withdraw(database, work, NOW + HOUR, "Its Open item closed: signed.")
        database.commit()

    assert line_of(work).fate == "withdrawn by Atlas"


@pytest.mark.parametrize(("was_seen", "fate"), [(True, "seen and left"), (False, "never seen")])
def test_a_question_that_went_unanswered_is_left_only_when_it_was_seen(
    was_seen: bool, fate: str
) -> None:
    work = wake_up("pricing")
    asks(work)
    if was_seen:
        seen(work, "atlas", at=NOW + 60)
    with closing(connect()) as database:
        card_moments.keep(database, work, NOW + HOUR, "before the call")
        assert work in card_expiry.expire_due(database, NOW + 2 * HOUR)
        database.commit()

    assert line_of(work).fate == fate


def test_a_question_still_waiting_a_day_after_it_was_seen_was_left() -> None:
    work = wake_up("pricing")
    asks(work)
    seen(work, "atlas", at=NOW + 60)

    assert line_of(work, until=NOW + HOUR).fate == "waiting"
    assert line_of(work, until=NOW + DAY + HOUR).fate == "seen and left"


def test_a_result_went_by_itself_and_rang_nothing() -> None:
    card = result(wake_up("pricing"))

    went = line_of(card)
    assert (went.shown_as, went.fate, went.arrival) == ("result", "went by itself", "no notice")


def test_a_card_whose_notice_a_device_showed_rang() -> None:
    work = wake_up("pricing")
    asks(work)
    with closing(connect()) as database:
        notifications.record(database, work, NOW)
        database.execute("UPDATE task_notifications SET settlement_checked=1")
        database.commit()
        assert notifications.claim(database, "mac-1", None, NOW + 300)

    assert line_of(work).arrival == "rang"


def test_a_card_atlas_chose_to_bring_quietly_arrived_quietly_even_once_its_notice_settled() -> None:
    work = wake_up("pricing")
    asks(work)
    with closing(connect()) as database:
        notifications.quiet(database, work, "the user leaves pricing questions alone", NOW)
        notifications.record(database, work, NOW)
        database.commit()

    assert line_of(work).arrival == "quiet"


def test_a_change_left_asleep_that_the_user_answered_within_three_days_is_a_miss() -> None:
    asleep("pricing")
    users_reply("pricing", NOW + 2 * DAY)
    asleep("renewal")
    users_reply("renewal", NOW + 4 * DAY)
    asleep("quiet")

    [miss] = log(until=NOW + 5 * DAY)
    assert (miss.fate, miss.started.thread, miss.card) == ("missed", "pricing", None)


def test_a_wake_up_that_brought_nothing_is_no_card_or_a_miss() -> None:
    quiet = wake_up("pricing")
    ended(quiet)
    missed = wake_up("renewal")
    ended(missed)
    users_reply("renewal", NOW + DAY)

    fates = {line.started.thread: line.fate for line in log(until=NOW + 4 * DAY)}
    assert fates == {"pricing": "no card", "renewal": "missed"}


def test_a_routines_card_and_a_chats_card_get_no_line() -> None:
    routine_run()
    users_chat()

    assert log() == []


def test_the_weekly_number_counts_the_lines() -> None:
    acted = draft(wake_up("pricing"))
    seen(acted, "approval", at=NOW + 60)
    sent(acted, at=NOW + 120)
    left = wake_up("renewal")
    finding(left)
    seen(left, "atlas", at=NOW + 60)
    declined = draft(wake_up("contract"))
    seen(declined, "approval", at=NOW + 60)
    with closing(connect()) as database:
        approvals.dismiss(database, declined, now=NOW + 360, by="pressed")
        database.commit()
    finding(wake_up("unseen"))
    asleep("missed")
    users_reply("missed", NOW + HOUR)

    week = cards_log.numbers(log(), days=7)

    assert (week.brought, week.seen) == (4, 3)
    assert week.by_fate == {
        "acted as written": 1,
        "seen and left": 1,
        "dismissed": 1,
        "never seen": 1,
        "missed": 1,
    }
    assert week.dismissed_by_reason == {"": 1}
    assert week.median_seconds_to_decide == 180
    assert (week.seen_asking, week.acted_on, week.acted_on_rate) == (2, 1, 0.5)
    assert week.rings_a_day == 0


def test_acted_on_counts_only_the_seen_cards_that_asked_something() -> None:
    acted = draft(wake_up("pricing"))
    seen(acted, "approval", at=NOW + 60)
    sent(acted, at=NOW + 120)
    discussed = wake_up("renewal")
    finding(discussed)
    seen(discussed, "atlas", at=NOW + 60)
    with closing(connect()) as database:
        database.execute(
            "UPDATE execution_cards SET discussion_session_id='talk' WHERE task_id=?", (discussed,)
        )
        database.commit()
    unseen = draft(wake_up("contract"))
    sent(unseen, at=NOW + 120)

    week = cards_log.numbers(log(), days=7)

    assert week.by_fate["answered"] == 1 and week.by_fate["acted as written"] == 2
    assert (week.seen, week.seen_asking, week.acted_on, week.acted_on_rate) == (2, 1, 1, 1.0)


def test_full_body_rewrite_measures_high_edit_ratio_despite_internal_metadata() -> None:
    work = wake_up("pricing")
    card_id = draft(work)
    proposed = {
        "connection_id": "conn-very-long-internal-connection-id-1234567890",
        "from_account": "rowan.ellington@enterprise-acme.example.com",
        "thread_id": "thread-gmail-9876543210abcdef9876543210abcdef",
        "replying_to": "msg-gmail-1234567890abcdef1234567890abcdef",
        "message_id": "<cafebabe-1234-5678-90ab-cdef12345678@mail.gmail.com>",
        "draft_id": "draft-abcdef1234567890",
        "account": "rowan.ellington@enterprise-acme.example.com",
        "provider": "google",
        "original": "On Monday Dana wrote: "
        + ("Please send over the enterprise pricing deck. " * 25),
        "to": ["dana@globex.com"],
        "cc": [],
        "bcc": [],
        "subject": "Re: Pricing",
        "body": (
            "Hi Dana,\n\n"
            "Thank you so much for reaching out about our Q4 enterprise pricing tiers. "
            "I have attached the standard breakdown with volume discounts for 50 seats. "
            "Please let me know what time next week works best to review.\n\n"
            "Best regards,\nRowan"
        ),
    }
    rewritten = {
        **proposed,
        "body": "Dana -- skip the deck, we can do $36k flat if signed by Friday. Confirm?",
    }
    with closing(connect()) as database:
        database.execute(
            "UPDATE approvals SET payload=? WHERE id=?",
            (__import__("json").dumps(proposed, sort_keys=True), card_id),
        )
        approvals.start_sending(database, card_id, rewritten, now=NOW + 60, by="pressed")
        approvals.finish(database, card_id, "sent", result_id="sent-rewrite")
        database.commit()

    edited = line_of(card_id)
    assert edited.fate == "acted after edits"
    assert edited.edited is not None and edited.edited >= 0.70, f"got {edited.edited}"


def test_working_and_cant_tell_cards_never_count_as_acted() -> None:
    sending_card = draft(wake_up("pricing"))
    seen(sending_card, "approval", at=NOW + 60)
    unknown_card = draft(wake_up("renewal"))
    seen(unknown_card, "approval", at=NOW + 60)
    with closing(connect()) as database:
        sending_obj = approvals.find_card(database, sending_card)
        unknown_obj = approvals.find_card(database, unknown_card)
        assert sending_obj is not None and unknown_obj is not None
        approvals.start_sending(
            database, sending_card, sending_obj.payload, now=NOW + 120, by="pressed"
        )
        approvals.start_sending(
            database, unknown_card, unknown_obj.payload, now=NOW + 120, by="pressed"
        )
        approvals.finish(database, unknown_card, "unknown", problem="Timed out.")
        database.commit()

    in_flight = line_of(sending_card, until=NOW + 2 * DAY)
    assert in_flight.fate == "waiting"
    assert in_flight.after is None

    uncertain = line_of(unknown_card, until=NOW + 2 * DAY)
    assert uncertain.fate == "failed"
    assert uncertain.after == "can't tell if it went"

    week = cards_log.numbers(log(until=NOW + 2 * DAY), days=7)
    assert week.acted_on == 0
