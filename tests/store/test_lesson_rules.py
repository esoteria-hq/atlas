"""What the Lessons review shows the model of a long window, and what an update of a line on fresh
cards becomes (`store.lesson_rules`): no database, model or clock."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest

from atlas.memory.lessons import Evidence, Lesson, Lessons, Replace, Section
from atlas.store import lesson_rules
from atlas.store.cards_log import Line, Started
from atlas.store.lesson_rules import Proposed

NOW = datetime(2026, 11, 19, 15, 0, tzinfo=UTC)
DAY = 24 * 3600.0
LINE = "CI failure mail from GitHub: bring it quietly."


def card(ago: float, thread: str, *, heading: str = "CI failed") -> Line:
    at = NOW.timestamp() - ago * DAY
    return Line(
        at=at,
        started=Started("event", app="mail.changed", sender="ci@github.com", thread=thread),
        item=None,
        card="approval",
        card_id=f"real-{thread}-{ago}",
        shown_as="approval",
        kind="email.send",
        heading=heading,
        tag=None,
        money=None,
        arrival="rang",
        seen_at=at + 3600,
        fate="seen and left",
        decided_at=None,
        edited=None,
        discussed=False,
        after=None,
    )


def test_a_long_window_keeps_the_newest_week_whole_and_drops_the_oldest_days_first() -> None:
    long = "x" * 300
    lines = [card(ago, f"t{ago}", heading=long) for ago in range(27, 0, -1) for _ in range(10)]

    material = lesson_rules.prepare(lines, Lessons(), (), zone=UTC, now=NOW)

    assert len(material.log) <= lesson_rules.LOG_CHARS + 2_000
    shown = {line.started.thread for line in material.cards.values()}
    assert {f"t{ago}" for ago in range(1, 7)} <= shown, "the newest week is whole"
    assert "t27" not in shown, "the oldest day went first"
    assert material.seen == len(lines), "every seen card counts, shown or not"


def test_an_update_on_fresh_cards_gets_a_record_checked_today() -> None:
    old = Evidence(date(2026, 9, 1), date(2026, 11, 1), 4, 0, 0, ("old-1",))
    lines = [card(ago, f"t{ago}") for ago in (1, 2, 3, 4)]
    file = Lessons((Lesson("bring_less", LINE, old),))
    material = lesson_rules.prepare(lines, file, (), zone=UTC, now=NOW)
    cited = tuple(material.cards)

    judged = lesson_rules.judged(
        material, [Proposed("update", None, "CI failure mail", "", cited, "Still left alone.")]
    )

    [replaced] = judged.kept
    assert isinstance(replaced, Replace)
    assert (replaced.line, replaced.words, replaced.section) == (LINE, LINE, "bring_less")
    assert replaced.evidence.checked == NOW.date()
    assert replaced.evidence.since == (NOW - timedelta(days=4)).date()
    assert replaced.evidence.seen == 4
    assert judged.refused == ()


def test_an_edit_citing_a_buyers_cards_is_refused_and_on_marginal_cards_kept() -> None:
    lines = [card(ago, f"t{ago}") for ago in (1, 2, 3, 4)]
    words = "Replies drafted to Dana at Northwind: bring them quietly."
    buyer: dict[str, lesson_rules.Never] = {line.card_id or "": "buyer" for line in lines[:1]}

    def judged(never: dict[str, lesson_rules.Never]) -> lesson_rules.Judged:
        material = lesson_rules.prepare(lines, Lessons(), (), zone=UTC, now=NOW, never=never)
        edit = Proposed("add", "bring_less", "", words, tuple(material.cards), "Left alone.")
        return lesson_rules.judged(material, [edit])

    refused = judged(buyer)
    marginal = judged({})

    assert refused.kept == ()
    assert [each.reason for each in refused.refused] == ["about_a_buyer"]
    assert len(marginal.kept) == 1 and marginal.refused == ()


def test_one_line_changes_once_a_run() -> None:
    old = Evidence(date(2026, 9, 1), date(2026, 11, 1), 4, 0, 0, ("old-1",))
    lines = [card(ago, f"t{ago}") for ago in (1, 2, 3, 4)]
    file = Lessons((Lesson("bring_less", LINE, old),))
    material = lesson_rules.prepare(lines, file, (), zone=UTC, now=NOW)
    cited = tuple(material.cards)

    judged = lesson_rules.judged(
        material,
        [
            Proposed("update", None, LINE, "", cited, "Still left alone."),
            Proposed("remove", None, LINE, "", (), "Changed my mind."),
        ],
    )

    assert len(judged.kept) == 1
    assert [refused.reason for refused in judged.refused] == ["changed_twice"]


def test_a_line_quoted_with_its_record_is_the_line() -> None:
    old = Evidence(date(2026, 9, 1), date(2026, 11, 1), 4, 0, 0, ("old-1",))
    file = Lessons((Lesson("bring_less", LINE, old),))
    material = lesson_rules.prepare([], file, (), zone=UTC, now=NOW)
    quoted = f"- {LINE} ({old.words()})"

    judged = lesson_rules.judged(material, [Proposed("remove", None, quoted, "", (), "Mine.")])

    assert [(type(each).__name__, getattr(each, "line", "")) for each in judged.kept] == [
        ("Remove", LINE)
    ]


def _one_thread_in_a_minute() -> list[Line]:
    lines = [replace(card(1 + n / 24 / 60 / 3, "podcast-1"), card_id=f"pod-{n}") for n in range(3)]
    return [*lines[:2], replace(lines[2], fate="handled elsewhere")]


def _three_threads_one_handled_elsewhere() -> list[Line]:
    lines = [card(ago, f"t{ago}") for ago in (1, 2, 3, 4)]
    return [*lines[:3], replace(lines[3], fate="handled elsewhere")]


@pytest.mark.parametrize("section", ["bring_less", "how_to_bring"])
@pytest.mark.parametrize(
    ("seeded", "bring_less_reason", "how_to_bring_reason"),
    [
        (_one_thread_in_a_minute, "acted_on", "handled_elsewhere"),
        (
            lambda: [card(1 + n / 24, "podcast-1") for n in range(4)],
            "too_few_threads",
            "too_few_threads",
        ),
        (lambda: [card(1 + n / 24, f"t{n}") for n in range(4)], "too_few_days", "too_few_days"),
        (_three_threads_one_handled_elsewhere, "acted_on", "handled_elsewhere"),
        (lambda: [card(ago, f"t{ago}") for ago in (1, 2, 3)], "too_few_cards", "too_few_cards"),
    ],
    ids=["one-thread-one-minute", "one-thread", "one-day", "handled-elsewhere", "three-cards"],
)
def test_a_line_that_can_quieten_a_kind_meets_one_bar_whichever_section_it_names(
    section: Section, seeded: Any, bring_less_reason: str, how_to_bring_reason: str
) -> None:
    lines = seeded()
    material = lesson_rules.prepare(lines, Lessons(), (), zone=UTC, now=NOW)
    words = "Podcast guest invitations: bring them quietly; the user left them."
    expected = bring_less_reason if section == "bring_less" else how_to_bring_reason

    judged = lesson_rules.judged(
        material, [Proposed("add", section, "", words, tuple(material.cards), "Left alone.")]
    )

    assert judged.kept == ()
    assert [each.reason for each in judged.refused] == [expected]


def test_keep_bringing_crystallizes_from_two_acted_cards_across_two_threads() -> None:
    lines = [
        replace(card(ago, f"deal-{ago}", heading="Competitor move"), fate="acted as written")
        for ago in (1, 3)
    ]
    material = lesson_rules.prepare(lines, Lessons(), (), zone=UTC, now=NOW)
    assert material.acted == 2
    assert material.worth_a_call is True

    words = (
        "Competitor pricing moves: keep bringing them with impact summaries; "
        "the user acted on both."
    )
    judged = lesson_rules.judged(
        material,
        [Proposed("add", "keep_bringing", "", words, tuple(material.cards), "Acted on two.")],
    )
    assert len(judged.kept) == 1
    assert judged.refused == ()


@pytest.mark.parametrize(
    ("bound", "refusal"),
    [
        ("buyer", "about_a_buyer"),
        ("money", "about_money"),
        ("watched", "watched"),
        ("deadline", "has_deadline"),
    ],
)
def test_never_bounds_block_bring_less_but_allow_keep_bringing_and_how_to_bring(
    bound: lesson_rules.Never, refusal: str
) -> None:
    seen_lines = [card(ago, f"deal-{ago}") for ago in (1, 2, 3, 4)]
    acted_lines = [
        replace(card(ago, f"deal-{ago}"), fate="acted after edits") for ago in (1, 2, 3, 4)
    ]
    never_seen: dict[str, lesson_rules.Never] = {seen_lines[0].card_id or "": bound}
    never_acted: dict[str, lesson_rules.Never] = {acted_lines[0].card_id or "": bound}

    bring_less_mat = lesson_rules.prepare(
        seen_lines, Lessons(), (), zone=UTC, now=NOW, never=never_seen
    )
    blocked = lesson_rules.judged(
        bring_less_mat,
        [
            Proposed(
                "add",
                "bring_less",
                "",
                "Buyer renewal drafts: bring them quietly.",
                tuple(bring_less_mat.cards),
                "Left alone.",
            )
        ],
    )
    assert blocked.kept == ()
    assert [each.reason for each in blocked.refused] == [refusal]

    acted_mat = lesson_rules.prepare(
        acted_lines, Lessons(), (), zone=UTC, now=NOW, never=never_acted
    )
    keep_res = lesson_rules.judged(
        acted_mat,
        [
            Proposed(
                "add",
                "keep_bringing",
                "",
                "Buyer renewal drafts: keep bringing them; the user sent four.",
                tuple(acted_mat.cards)[:2],
                "Acted on.",
            )
        ],
    )
    assert len(keep_res.kept) == 1 and keep_res.refused == ()

    how_res = lesson_rules.judged(
        acted_mat,
        [
            Proposed(
                "add",
                "how_to_bring",
                "",
                "Buyer renewal drafts: keep them under three sentences; the user shortened four.",
                tuple(acted_mat.cards),
                "Edited repeatedly.",
            )
        ],
    )
    assert len(how_res.kept) == 1 and how_res.refused == ()
