"""What the Lessons review may offer the user (`store.lesson_offers`): each offer's bar, counted by
code from the cards the model cited, and the rules over offers made before. No database, model or
clock."""

from dataclasses import replace
from datetime import UTC, date, datetime

from atlas.memory.lessons import Evidence, Lesson, Lessons
from atlas.store import lesson_offers
from atlas.store.card_fates import Fate
from atlas.store.cards_log import Line, Started
from atlas.store.lesson_offers import Before, Draft, Material, Offer, Proposed

NOW = datetime(2026, 11, 19, 15, 0, tzinfo=UTC).timestamp()
DAY = 24 * 3600.0
QUIETLY = "CI failure mail from GitHub: bring it quietly."
TO_DANA = "Send emails from me@acme.com to dana@globex.com without a draft card"
WATCH = "Watch for any charge over $100"


def card(n: int, ago: float, fate: Fate = "seen and left", *, seen: bool = True) -> Line:
    at = NOW - ago * DAY
    return Line(
        at=at,
        started=Started("event", app="mail.changed", sender="x@y.com", thread=f"t{n}"),
        item=None,
        card="approval",
        card_id=f"real-{n}",
        shown_as="approval",
        kind="email.send",
        heading="Re: pricing",
        tag=None,
        money=None,
        arrival="rang",
        seen_at=at + 60 if seen else None,
        fate=fate,
        decided_at=None,
        edited=None,
        discussed=False,
        after=None,
    )


def material(
    lines: list[Line],
    *,
    drafts: dict[str, Draft] | None = None,
    before: list[Before] | None = None,
    preferences: tuple[str, ...] = (),
    checks: tuple[str, ...] = (),
) -> Material:
    evidence = Evidence(date(2026, 10, 1), date(2026, 11, 12), 4, 0, 0, ())
    return Material(
        cards={f"c{i + 1}": line for i, line in enumerate(lines)},
        lines=lines,
        lessons=Lessons((Lesson("bring_less", QUIETLY, evidence),)),
        preferences=preferences,
        checks=checks,
        drafts=drafts or {},
        before=before or [],
        now=NOW,
    )


def ids(count: int) -> tuple[str, ...]:
    return tuple(f"c{i + 1}" for i in range(count))


def stop(count: int) -> Proposed:
    return Proposed("stop_bringing", QUIETLY, "CI failure mail from GitHub", ids(count))


def to_dana(lines: list[Line], *, rule: str | None = TO_DANA) -> dict[str, Draft]:
    return {
        line.card_id or "": Draft(rule, "Dana Lee", "email", line.fate == "acted as written")
        for line in lines
    }


def test_stop_bringing_rests_on_six_seen_cards_over_two_weeks() -> None:
    lines = [card(n, ago) for n, ago in enumerate((1, 3, 5, 8, 11, 15))]

    offer = lesson_offers.judged(material(lines), stop(6))

    assert offer == Offer(
        kind="stop_bringing",
        subject=QUIETLY,
        said=(
            "You left the last 6 cards of CI failure mail from GitHub alone over 2 weeks."
            " Stop bringing them?"
        ),
        change='Stop bringing me cards like "CI failure mail from GitHub".',
        changes="preferences",
        lesson=QUIETLY,
        cards=tuple(line.card_id for line in lines if line.card_id),
    )


def test_stop_bringing_is_refused_short_of_its_bar() -> None:
    week = [card(n, ago) for n, ago in enumerate((1, 2, 3, 4, 5, 6))]
    five = [card(n, ago) for n, ago in enumerate((1, 3, 5, 8, 15))]
    unseen = [card(n, ago, seen=n != 0) for n, ago in enumerate((1, 3, 5, 8, 11, 15))]
    acted = [
        card(n, ago, "acted as written" if n == 2 else "seen and left")
        for n, ago in enumerate((1, 3, 5, 8, 11, 15, 16))
    ]
    handled = [
        card(n, ago, "handled elsewhere" if n == 2 else "seen and left")
        for n, ago in enumerate((1, 3, 5, 8, 11, 15, 16))
    ]

    assert lesson_offers.judged(material(week), stop(6)) == "too_soon"
    assert lesson_offers.judged(material(five), stop(5)) == "too_few_cards"
    assert lesson_offers.judged(material(unseen), stop(6)) == "too_few_cards"
    assert lesson_offers.judged(material(acted), stop(7)) == "acted_on"
    assert lesson_offers.judged(material(handled), stop(7)) == "acted_on"
    lines = [card(n, ago) for n, ago in enumerate((1, 3, 5, 8, 11, 15))]
    no_lesson = replace(stop(6), line="Recruiter mail: bring it quietly.")
    assert lesson_offers.judged(material(lines), no_lesson) == "unknown_line"
    assert lesson_offers.judged(material(lines), replace(stop(6), cards=("c99",))) == (
        "unknown_card"
    )


def test_send_without_asking_names_the_person_after_eight_sent_as_written() -> None:
    lines = [card(n, n + 1, "acted as written") for n in range(8)]

    offer = lesson_offers.judged(
        material(lines, drafts=to_dana(lines)), Proposed("send_without_asking", "", "", ids(8))
    )

    assert isinstance(offer, Offer)
    assert offer.said == (
        "You sent my last 8 emails to Dana Lee as I wrote them."
        " Send emails to Dana Lee without asking me?"
    )
    assert (offer.subject, offer.change, offer.changes) == (TO_DANA, TO_DANA, "allow_automatically")


def test_send_without_asking_counts_the_sends_to_one_conversation_not_one_name() -> None:
    """Two people with one name share the rule's words; each DM is its own conversation."""
    lines = [card(n, n + 1, "acted as written") for n in range(8)]
    rule = "Send Slack messages from maya@northwind.io to Priya Rao without a draft card"
    drafts = {
        line.card_id or "": Draft(
            rule, "Priya Rao", "Slack message", True, "D_OURS" if n % 2 else "D_THEIRS"
        )
        for n, line in enumerate(lines)
    }

    offer = lesson_offers.judged(
        material(lines, drafts=drafts), Proposed("send_without_asking", "", "", ids(8))
    )

    assert offer == "not_one_person"


def test_send_without_asking_is_refused_unless_the_newest_eight_went_as_written() -> None:
    seven = [card(n, n + 1, "acted as written") for n in range(7)]
    edited = [*seven, card(7, 0.5, "acted after edits"), card(8, 9, "acted as written")]
    older_edit = [*seven, card(7, 8, "acted as written"), card(8, 20, "acted after edits")]
    send = Proposed("send_without_asking", "", "", ids(8))

    assert (
        lesson_offers.judged(material(seven, drafts=to_dana(seven)), replace(send, cards=ids(7)))
        == "too_few_cards"
    )
    assert lesson_offers.judged(
        material(edited, drafts=to_dana(edited)),
        replace(send, cards=("c1", "c2", "c3", "c4", "c5", "c6", "c7", "c9")),
    ) == ("edited_lately")
    assert isinstance(
        lesson_offers.judged(material(older_edit, drafts=to_dana(older_edit)), send), Offer
    ), "an edit older than the newest eight doesn't count against it"


def test_send_without_asking_is_never_made_for_a_send_the_floor_keeps_on_its_card() -> None:
    lines = [card(n, n + 1, "acted as written") for n in range(8)]
    send = Proposed("send_without_asking", "", "", ids(8))
    mixed = to_dana(lines) | {"real-3": Draft("Send emails to sam@acme.com", "Sam", "email", True)}

    floor_kept = material(lines, drafts=to_dana(lines, rule=None))
    assert lesson_offers.judged(floor_kept, send) == "not_one_person"
    assert lesson_offers.judged(material(lines, drafts=mixed), send) == "not_one_person"
    assert lesson_offers.judged(material(lines), send) == "not_one_person", "no draft: no rule"


def test_still_want_rests_on_ten_cards_of_the_users_line_left_alone() -> None:
    lines = [card(n, n + 1) for n in range(9)]
    lines.append(replace(card(9, 11, "dismissed"), reason="not_useful"))
    still = Proposed("still_want", WATCH, "", ids(10))

    offer = lesson_offers.judged(material(lines, checks=(WATCH,)), still)

    assert isinstance(offer, Offer)
    assert (offer.subject, offer.change, offer.changes) == (WATCH, WATCH, "standing_checks")
    assert offer.said.startswith(f'You asked me: "{WATCH}." You left the last 10 cards')
    wrong_time = [*lines[:9], replace(card(9, 11, "dismissed"), reason="wrong_time")]
    assert lesson_offers.judged(material(wrong_time, checks=(WATCH,)), still) == "too_few_cards"
    acted = [*lines, card(10, 12, "answered")]
    assert lesson_offers.judged(
        material(acted, checks=(WATCH,)), replace(still, cards=ids(11))
    ) == ("acted_on")
    assert lesson_offers.judged(material(lines), still) == "unknown_line", "not the user's line"


def test_one_offer_at_a_time_one_a_week_and_never_one_answered_or_left_before() -> None:
    lines = [card(n, ago) for n, ago in enumerate((1, 3, 5, 8, 11, 15))]
    made = NOW - 8 * DAY

    def judged(*before: Before) -> object:
        return lesson_offers.judged(material(lines, before=list(before)), stop(6))

    assert judged(Before("still_want", WATCH, made, "waiting")) == "one_waits"
    assert judged(Before("still_want", WATCH, NOW - 3 * DAY, "answered")) == "one_this_week"
    assert judged(Before("stop_bringing", QUIETLY, made, "answered")) == "offered_before"
    assert judged(Before("stop_bringing", QUIETLY, made, "ended seen")) == "offered_before"
    assert isinstance(judged(Before("stop_bringing", QUIETLY, made, "ended unseen")), Offer)
    assert isinstance(judged(Before("still_want", WATCH, made, "answered")), Offer)


MORE = "Wants Atlas to be more proactive and flag more on its own."


def test_a_general_ask_for_more_is_offered_as_eager_once_ever() -> None:
    offer = lesson_offers.eager([MORE], [], level=None)

    assert isinstance(offer, Offer)
    assert offer.kind == "set_eager"
    assert (offer.change, offer.changes, offer.lesson, offer.cards) == ("Eager", "level", None, ())
    assert offer.said == f'You asked me: "{MORE}" Bring you more, on Eager?'
    assert lesson_offers.eager([], [], level=None) is None, "nothing asks for more"
    assert lesson_offers.eager([MORE], [], level="balanced") is None, "the user chose Balanced"
    assert lesson_offers.eager([MORE], [], level="quiet") is None, "the user chose Quiet"
    for state in ("waiting", "answered", "ended seen", "ended unseen"):
        before = [Before("set_eager", "eager", NOW - 30 * DAY, state)]
        assert lesson_offers.eager([MORE], before, level=None) is None, f"offered once, {state}"


def test_the_eager_offer_waits_behind_another_offer_but_never_holds_the_week() -> None:
    lines = [card(n, ago) for n, ago in enumerate((1, 3, 5, 8, 11, 15))]
    waiting = Before("stop_bringing", "Recruiter mail: bring it quietly.", NOW - DAY, "waiting")
    yesterday = Before("set_eager", "eager", NOW - DAY, "answered")

    assert lesson_offers.eager([MORE], [waiting], level=None) is None, "one offer at a time"
    offer = lesson_offers.judged(material(lines, before=[yesterday]), stop(6))
    assert isinstance(offer, Offer), "the review's offer of the week is its own"
    eager_waits = Before("set_eager", "eager", NOW - DAY, "waiting")
    assert lesson_offers.judged(material(lines, before=[eager_waits]), stop(6)) == "one_waits"
