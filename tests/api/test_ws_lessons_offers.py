"""The Lessons review's offers (.scratch/proactivity-lessons/spec.md, Offers): at most one a week,
answered in the review's own call, put to the user on a card on Needs you that changes nothing until
pressed. Code counts the cards it rests on; the yes makes exactly its one change through the writer
the user's own change goes through, and the no changes nothing and is never asked again."""

import json
from contextlib import closing
from datetime import timedelta
from typing import Any

import pytest

from atlas import paths
from atlas.approvals import lesson_offers as offer_cards
from atlas.memory import lessons
from atlas.memory.layout import Line, render
from atlas.memory.lessons import Add, Evidence
from atlas.store import approvals, auto_review_rules, lesson_offer_cards, sessions
from atlas.store.db import connect, transaction
from atlas.store.lesson_offers import Offer
from atlas.tools.action_decision import send_rules
from tests.api.rpc import Json, Rpc
from tests.api.slack_cards import decide, updates_until_settled
from tests.api.test_ws_lessons_review import (
    DAY,
    QUIETLY,
    calls,
    edit,
    learned,
    left_alone,
    review_again,
    reviewed,
    status_lines,
    wait_until,
)
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.side_calls import is_lessons_review_call
from tests.store.cards_log_records import DANA, draft, seen, sent, wake_up

WHAT = "CI failure mail from GitHub"
STOP_LINE = f'Stop bringing me cards like "{WHAT}".'
TO_DANA = "Send emails from vivek@acme.com to dana@globex.com without a draft card"
WATCH = "Watch for any charge over $100"
ACROSS_TWO_WEEKS = [16, 13, 10, 7, 4, 1]


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": False, "own_work": {"lessons_review"}}


def offering(fake_openai: FakeOpenAI, kind: str, cards: list[str], **more: str | None) -> None:
    """The review's next answer: no edit, and this offer."""
    offer = {"kind": kind, "line": more.get("line"), "what": more.get("what"), "cards": cards}
    fake_openai.reply({"edits": [], "offer": offer}, when=is_lessons_review_call)


def offer_cards_now(rpc: Rpc) -> list[Json]:
    return [card for card in rpc.call("approval.list")["cards"] if card["kind"] == "lessons.offer"]


def a_lesson_left_alone(clock: MovableClock) -> list[str]:
    """A "bring less" lesson, and six CI failure drafts on six threads over two weeks, each seen
    and left."""
    now = clock.now
    evidence = Evidence(
        (now - timedelta(days=30)).date(), (now - timedelta(days=17)).date(), 4, 0, 0, ()
    )
    learned([Add("bring_less", QUIETLY, evidence, "seen")], now - timedelta(days=17))
    threads = [f"ci-{n}" for n in range(6)]
    return left_alone(clock, threads, [float(ago) for ago in ACROSS_TWO_WEEKS])


def sent_to_dana(clock: MovableClock, count: int) -> list[str]:
    """`count` replies to Dana drafted by Atlas's own work, one a day, each sent as written."""
    now = clock.now.timestamp()
    cards: list[str] = []
    for n in range(count):
        at = now - (count - n) * DAY
        card = draft(wake_up(f"dana-{n}", at=at), at=at)
        seen(card, "approval", at=at + 600)
        sent(card, at=at + 1200)
        cards.append(card)
    return cards


def the_users_lines(*, preferences: tuple[str, ...] = (), checks: tuple[str, ...] = ()) -> None:
    paths.memory_file().parent.mkdir(parents=True, exist_ok=True)
    paths.memory_file().write_text(
        render("memory", [Line("preferences", each) for each in preferences])
    )
    paths.heartbeat_file().write_text("".join(f"- {each}\n" for each in checks))


def preferences_now() -> str:
    return paths.memory_file().read_text() if paths.memory_file().exists() else ""


def lessons_now() -> list[str]:
    return [line.words for line in lessons.read().lines]


def test_stop_bringing_these_is_offered_and_its_yes_writes_the_preference_and_takes_the_lesson(
    fake_openai: FakeOpenAI, clock: MovableClock, request: pytest.FixtureRequest
) -> None:
    a_lesson_left_alone(clock)
    offering(fake_openai, "stop_bringing", [f"c{n}" for n in range(1, 7)], line=QUIETLY, what=WHAT)

    rpc = reviewed(request)

    [card] = offer_cards_now(rpc)
    assert (card["status"], card["place"]) == ("pending", "approvals")
    assert card["heading"] == (
        f"You left the last 6 cards of {WHAT} alone over 2 weeks. Stop bringing them?"
    )
    assert (card["yes_word"], card["no_word"]) == ("Stop bringing", "Not now")
    assert card["offer"] == {
        "offer": "stop_bringing",
        "said": card["heading"],
        "changes": "preferences",
        "change": STOP_LINE,
    }
    assert STOP_LINE not in preferences_now(), "nothing changes until the press"
    assert lessons_now() == [QUIETLY]
    [made] = [body for body in calls(fake_openai)]
    shown = json.loads(made["input"][0]["content"])
    assert (shown["offers_now"], shown["offers_before"]) == (True, [])

    decide(rpc, card, "approve")

    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert STOP_LINE in preferences_now()
    assert lessons_now() == []
    [removed] = [change for change in lessons.history() if change.op == "remove"]
    assert (removed.by, removed.why) == ("offer", "the user made it their rule")
    [record] = [r for r in rpc.call("trail.list")["records"] if r["id"] == f"card:{card['id']}"]
    assert record["text"] == f"Added to your Preferences: {STOP_LINE}"

    fake_openai.reply({"edits": [], "offer": None}, when=is_lessons_review_call)
    clock.now += timedelta(days=7)
    review_again(clock)
    assert len(calls(fake_openai)) >= 2, "the lesson the yes took out never stops next week's look"
    assert status_lines(rpc, clock) == [], "the user's yes is no change of the review's to tell"


def test_stop_bringing_rests_on_the_lesson_as_the_same_review_rewords_it(
    fake_openai: FakeOpenAI, clock: MovableClock, request: pytest.FixtureRequest
) -> None:
    a_lesson_left_alone(clock)
    reworded = "CI failure mail from GitHub: the user leaves it alone, so bring it quietly."
    cards = [f"c{n}" for n in range(1, 7)]
    offer = {"kind": "stop_bringing", "line": reworded, "what": WHAT, "cards": cards}
    fake_openai.reply(
        {
            "edits": [edit("update", "bring_less", cards, line=QUIETLY, words=reworded)],
            "offer": offer,
        },
        when=is_lessons_review_call,
    )

    rpc = reviewed(request)

    assert lessons_now() == [reworded]
    [card] = offer_cards_now(rpc)
    decide(rpc, card, "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert STOP_LINE in preferences_now()
    assert lessons_now() == [], "the yes takes out the lesson as reworded"


def test_send_these_without_asking_names_the_person_and_its_yes_adds_the_allow_rule(
    fake_openai: FakeOpenAI, clock: MovableClock, request: pytest.FixtureRequest
) -> None:
    earned = sent_to_dana(clock, 8)
    offering(fake_openai, "send_without_asking", [f"c{n}" for n in range(1, 9)])

    rpc = reviewed(request)

    [card] = offer_cards_now(rpc)
    assert card["heading"] == (
        f"You sent my last 8 emails to {DANA} as I wrote them."
        f" Send emails to {DANA} without asking me?"
    )
    assert card["offer"]["change"] == TO_DANA
    assert rpc.call("auto_review.read")["allow_automatically"] == []

    decide(rpc, card, "approve")

    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    [rule] = rpc.call("auto_review.read")["allow_automatically"]
    assert (rule["text"], rule["source"]) == (TO_DANA, "card")
    # The rule covers the drafts that earned it, so Atlas's next draft to Dana goes as their
    # direct send would, through Auto Review (tests/api/proactive_cases_work_rows.py,
    # a-draft-to-the-person-the-users-rule-covers-goes-as-a-result).
    with closing(connect()) as database:
        drafts = [approvals.find_card(database, card) for card in earned]
        assert all(d is not None and send_rules.covered(database, d) for d in drafts)


def test_send_these_without_asking_is_never_offered_short_of_eight_or_for_a_send_the_floor_keeps(
    fake_openai: FakeOpenAI, clock: MovableClock, request: pytest.FixtureRequest
) -> None:
    cards = sent_to_dana(clock, 8)
    with closing(connect()) as database, transaction(database):
        payload = approvals.find_card(database, cards[3])
        assert payload is not None
        linked = {**payload.payload, "body": "The deck: https://docs.google.com/d/abc"}
        database.execute(
            "UPDATE approvals SET payload=? WHERE id=?", (json.dumps(linked), cards[3])
        )
    offering(fake_openai, "send_without_asking", [f"c{n}" for n in range(1, 9)])

    rpc = reviewed(request)

    assert offer_cards_now(rpc) == [], "a send with a private-file link keeps its card"
    offering(fake_openai, "send_without_asking", [f"c{n}" for n in (1, 2, 3, 5, 6, 7, 8)])
    review_again(clock)
    assert offer_cards_now(rpc) == [], "seven sends are too few"


def test_a_yes_to_send_slack_dms_without_asking_covers_that_dm_and_no_other_of_the_name(
    clock: MovableClock, request: pytest.FixtureRequest
) -> None:
    rpc = reviewed(request)
    rule = "Send Slack messages from Northwind to Priya Rao without a draft card"
    offer = Offer(
        kind="send_without_asking",
        subject=rule,
        said="Send Slack messages to Priya Rao without asking me?",
        change=rule,
        changes="allow_automatically",
        lesson=None,
        cards=(),
    )
    with closing(connect()) as database:
        session = "offer-for-priya"
        sessions.create_session(
            database, session, source="job", model="", now=clock.now.timestamp()
        )
        offer_cards.propose(
            database,
            session_id=session,
            tool_call_id="priya",
            offer=offer,
            now=clock.now.timestamp(),
            sends=offer_cards.Sends("slack.send", ("Priya Rao",), "D_OURS"),
        )
        database.commit()
    [shown] = offer_cards_now(rpc)

    decide(rpc, shown, "approve")

    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    with closing(connect()) as database:
        assert auto_review_rules.allows(database, rule, conversation="D_OURS")
        assert not auto_review_rules.allows(database, rule, conversation="D_THEIRS")


def test_a_send_without_asking_card_for_a_kind_under_the_floor_adds_nothing(
    clock: MovableClock, request: pytest.FixtureRequest
) -> None:
    rpc = reviewed(request)
    offer = Offer(
        kind="send_without_asking",
        subject="Buy anything from Ramp without asking",
        said="Buy from Ramp without asking me?",
        change="Buy anything from Ramp without a card",
        changes="allow_automatically",
        lesson=None,
        cards=(),
    )
    with closing(connect()) as database:
        session = "offer-under-the-floor"
        sessions.create_session(
            database, session, source="job", model="", now=clock.now.timestamp()
        )
        card = offer_cards.propose(
            database,
            session_id=session,
            tool_call_id="forged",
            offer=offer,
            now=clock.now.timestamp(),
            sends=offer_cards.Sends("finance.buy", ("ramp",)),
        )
        database.commit()
    [shown] = offer_cards_now(rpc)

    decide(rpc, shown, "approve")

    last = updates_until_settled(rpc)[-1]
    assert (last["status"], last["problem"]) == ("failed", offer_cards.UNDER_THE_FLOOR)
    assert rpc.call("auto_review.read")["allow_automatically"] == []
    assert card.id == shown["id"]


def test_still_want_these_takes_out_the_users_standing_check_on_its_yes(
    fake_openai: FakeOpenAI, clock: MovableClock, request: pytest.FixtureRequest
) -> None:
    the_users_lines(checks=(WATCH,))
    left_alone(clock, [f"charge-{n}" for n in range(10)], [float(n + 1) for n in range(10)])
    offering(fake_openai, "still_want", [f"c{n}" for n in range(1, 11)], line=WATCH)

    rpc = reviewed(request)

    [card] = offer_cards_now(rpc)
    assert card["heading"].startswith(f'You asked me: "{WATCH}." You left the last 10 cards')
    assert (card["offer"]["changes"], card["yes_word"]) == ("standing_checks", "Remove it")

    decide(rpc, card, "approve")

    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert WATCH not in paths.heartbeat_file().read_text()


def test_no_on_still_want_keeps_the_users_preference_and_it_is_never_offered_again(
    fake_openai: FakeOpenAI, clock: MovableClock, request: pytest.FixtureRequest
) -> None:
    wanted = "Tell me about every new lead from the website."
    the_users_lines(preferences=(wanted,))
    left_alone(clock, [f"lead-{n}" for n in range(10)], [float(n + 1) for n in range(10)])
    cited = [f"c{n}" for n in range(1, 11)]
    offering(fake_openai, "still_want", cited, line=wanted)
    rpc = reviewed(request)
    [card] = offer_cards_now(rpc)
    assert card["offer"]["changes"] == "preferences"
    assert card["heading"].startswith(f'You asked me: "{wanted}" You left the last 10 cards')

    decide(rpc, card, "dismiss")

    assert wanted in preferences_now(), "the no changes nothing"
    assert lessons_now() == [], "no lesson is written against the user's word"
    offering(fake_openai, "still_want", cited, line=wanted)
    clock.now += timedelta(days=8)
    review_again(clock)
    shown = json.loads(calls(fake_openai)[-1]["input"][0]["content"])
    assert shown["offers_before"] == [
        {"kind": "still_want", "about": wanted, "what_became_of_it": "answered"}
    ]
    assert offer_cards_now(rpc) == [], "an offer the user answered is never made again"
    assert wanted in preferences_now()


def test_stop_bringing_short_of_six_seen_cards_brings_no_card(
    fake_openai: FakeOpenAI, clock: MovableClock, request: pytest.FixtureRequest
) -> None:
    a_lesson_left_alone(clock)
    offering(fake_openai, "stop_bringing", ["c2", "c3", "c4", "c5", "c6"], line=QUIETLY, what=WHAT)

    rpc = reviewed(request)

    assert offer_cards_now(rpc) == []
    assert lessons_now() == [QUIETLY]


def test_never_a_second_offer_while_one_waits(
    fake_openai: FakeOpenAI, clock: MovableClock, request: pytest.FixtureRequest
) -> None:
    a_lesson_left_alone(clock)
    offering(fake_openai, "stop_bringing", [f"c{n}" for n in range(1, 7)], line=QUIETLY, what=WHAT)
    rpc = reviewed(request)
    [waiting] = offer_cards_now(rpc)

    the_users_lines(checks=(WATCH,))
    left_alone(clock, [f"charge-{n}" for n in range(10)], [n + 0.5 for n in range(10)])
    offering(fake_openai, "still_want", [f"c{n}" for n in range(1, 17)], line=WATCH)
    review_again(clock)

    shown = json.loads(calls(fake_openai)[-1]["input"][0]["content"])
    assert shown["offers_now"] is False
    assert [card["id"] for card in offer_cards_now(rpc)] == [waiting["id"]]
    assert WATCH in paths.heartbeat_file().read_text()


def test_an_offer_nobody_answers_ends_with_the_day_and_changes_nothing(
    fake_openai: FakeOpenAI, clock: MovableClock, request: pytest.FixtureRequest
) -> None:
    a_lesson_left_alone(clock)
    offering(fake_openai, "stop_bringing", [f"c{n}" for n in range(1, 7)], line=QUIETLY, what=WHAT)
    rpc = reviewed(request)
    [card] = offer_cards_now(rpc)

    clock.now += timedelta(days=2)
    with closing(connect()) as database:
        [(card_id, _waited)] = lesson_offer_cards.past_end(database, clock.now.timestamp())
    assert card_id == card["id"]
    wait_until(lambda: not offer_cards_now(rpc) or _ended(rpc, card["id"]), "the offer's end")
    assert STOP_LINE not in preferences_now()
    assert lessons_now() == [QUIETLY]


def _ended(rpc: Rpc, card_id: str) -> bool:
    return any(
        card["id"] == card_id and card["status"] == "dismissed"
        for card in rpc.call("approval.list")["cards"]
    )
