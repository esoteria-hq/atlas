"""The weekly Lessons review
(docs/adr/2026-11-19-lessons-are-atlass-own-file-under-the-users-preferences.md): once a week
Atlas reads the Cards log of the last 28 days, LESSONS.md, the user's Preferences and Standing
checks and the lines they removed, and one model call answers with line edits. Code keeps an edit
only on enough cards the user saw, computes each line's record itself, lapses a line with no fresh
evidence, and says what changed in one line on What Atlas did."""

import json
import logging
import re
import time
from contextlib import closing
from datetime import date, datetime, timedelta
from typing import Any

import pytest

from atlas import paths
from atlas.api.lessons_review import LessonsReview
from atlas.memory import lessons
from atlas.memory.layout import Line, render
from atlas.memory.lessons import Add, Correct, Evidence, Remove
from atlas.store import jobs
from atlas.store import lessons_review as records
from atlas.store.db import connect, transaction
from tests.api.rpc import Json, Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.holds import Hold
from tests.fakes.side_calls import is_lessons_review_call
from tests.store.cards_log_records import draft, seen, sent, users_reply, wake_up
from tests.waits import HANG_GUARD

DAY = 24 * 3600.0
QUIETLY = "CI failure mail from GitHub: bring it quietly."


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": False, "own_work": {"lessons_review"}}


def wait_until(happened: Any, what: str) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while not happened():
        assert time.monotonic() < deadline, f"{what} did not happen"
        time.sleep(0.02)


def runs_ended() -> int:
    with closing(connect()) as database:
        return sum(
            1
            for run in jobs.job_runs(database)
            if run.job_id == records.JOB and run.finished_at is not None
        )


def reviewed(request: pytest.FixtureRequest) -> Rpc:
    """The engine started over what the test seeded, and its first look, a review, ended. Seeded
    first, so no work of the engine's takes up a Wake-up half made."""
    rpc: Rpc = request.getfixturevalue("rpc")
    wait_until(lambda: runs_ended() >= 1, "the review's first look")
    return rpc


def review_again(clock: MovableClock) -> None:
    """The review's job made due, as `atlas lessons review` makes it, and its run ended."""
    before = runs_ended()
    clock.now += timedelta(minutes=1)
    with closing(connect()) as database:
        jobs.set_due_now(database, records.JOB, now=clock.now.timestamp())
    wait_until(lambda: runs_ended() > before, "the review's run")


def calls(fake_openai: FakeOpenAI) -> list[Json]:
    return [body for body in fake_openai.side_requests if is_lessons_review_call(body)]


def material(fake_openai: FakeOpenAI) -> Json:
    [call] = calls(fake_openai)
    return json.loads(call["input"][0]["content"])


def left_alone(clock: MovableClock, threads: list[str], days: list[float]) -> list[str]:
    """A reply drafted on each of `threads`, `days[i]` days before now, seen an hour after it came
    and left waiting; their card ids."""
    now = clock.now.timestamp()
    cards: list[str] = []
    for thread, ago in zip(threads, days, strict=True):
        at = now - ago * DAY
        card = draft(wake_up(thread, at=at), at=at)
        seen(card, "approval", at=at + 3600)
        cards.append(card)
    return cards


def learned(edits: list[lessons.Edit], at: datetime) -> None:
    """Lines an earlier review added at `at`, in a run of its job that ended well."""
    lessons.edit(edits, by="review", now=at, forgotten=lambda _: False)
    with closing(connect()) as database, transaction(database):
        database.execute(
            "INSERT INTO job_runs (job_id, started_at, finished_at, status) VALUES (?, ?, ?, 'ok')",
            (records.JOB, at.timestamp(), at.timestamp() + 1),
        )


def edit(op: str, section: str | None, cards: list[str], **more: str) -> Json:
    return {
        "op": op,
        "section": section,
        "line": more.get("line"),
        "words": more.get("words", QUIETLY),
        "cards": cards,
        "why": more.get("why", "Four CI failure mails on four PRs were seen and left."),
    }


def answer(fake_openai: FakeOpenAI, *edits: Json) -> None:
    fake_openai.reply({"edits": list(edits), "offer": None}, when=is_lessons_review_call)


def file_text() -> str:
    return paths.lessons_file().read_text() if paths.lessons_file().exists() else ""


def log_records() -> list[Json]:
    log = paths.lessons_log_file()
    return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


def status_lines(rpc: Rpc, clock: MovableClock) -> list[Json]:
    """What Atlas did's lines saying what this week's review changed: learned, never an action.
    An earlier review the test seeded has its own line, days before."""
    return [
        record
        for record in rpc.call("trail.list")["records"]
        if record["text"].startswith("Atlas went over what it brought")
        and record["kind"] == "learned"
        and record["at"] > clock.now.timestamp() - DAY
    ]


def test_a_thin_week_makes_no_call(
    fake_openai: FakeOpenAI, clock: MovableClock, request: pytest.FixtureRequest
) -> None:
    left_alone(clock, ["ci-1", "ci-2", "ci-3"], [1, 2, 3])
    draft(wake_up("ci-4", at=clock.now.timestamp() - DAY), at=clock.now.timestamp() - DAY)

    rpc = reviewed(request)

    assert calls(fake_openai) == [], "three seen cards and no miss are too few to look at"
    assert status_lines(rpc, clock) == []


def test_the_review_reads_the_log_numbers_lessons_preferences_checks_and_removed_lines(
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    request: pytest.FixtureRequest,
) -> None:
    rule = "Always bring the user anything from Acme's finance team."
    paths.memory_file().parent.mkdir(parents=True, exist_ok=True)
    paths.memory_file().write_text(render("memory", [Line("preferences", rule)]))
    paths.heartbeat_file().write_text("- Watch for any charge over $100\n")
    now = clock.now
    kept = Evidence(date(2026, 10, 1), now.date(), 4, 4, 0, ("old-1",))
    learned(
        [
            Add("keep_bringing", "Acme renewal drafts: keep bringing them.", kept, "seen"),
            Add("how_to_bring", "Dependabot mail: bring it as one card a day.", kept, "x"),
        ],
        now - timedelta(days=3),
    )
    lessons.edit(
        [Remove("Dependabot", "I want these")],
        by="page",
        now=now - timedelta(days=2),
        forgotten=lambda _: False,
    )
    left_alone(clock, ["ci-1", "ci-2", "ci-3", "ci-4", "ci-5"], [1, 2, 3, 4, 5])
    answer(fake_openai)

    reviewed(request)

    sent_to = material(fake_openai)
    log = sent_to["cards_log"]
    assert re.findall(r"card (c\d+)", log) == ["c1", "c2", "c3", "c4", "c5"], log
    assert "thread ci-3" in log and "seen and left" in log
    assert "brought 5, seen 5" in log, "the numbers head the log"
    assert (
        "Acme renewal drafts: keep bringing them. (4 seen, 4 acted on, since Oct 1)"
        in (sent_to["lessons"])
    )
    assert sent_to["the_users_preferences"] == [rule]
    assert sent_to["standing_checks"] == ["Watch for any charge over $100"]
    assert [each["words"] for each in sent_to["removed_by_the_user"]] == [
        "Dependabot mail: bring it as one card a day."
    ]


def test_a_bring_less_line_on_four_seen_cards_is_kept_with_the_record_code_counted(
    fake_openai: FakeOpenAI, clock: MovableClock, request: pytest.FixtureRequest
) -> None:
    cards = left_alone(clock, ["ci-1", "ci-2", "ci-3", "ci-4"], [1, 2, 3, 4])
    unseen_at = clock.now.timestamp() - 1.5 * DAY
    draft(wake_up("ci-5", at=unseen_at), at=unseen_at)
    left_alone(clock, ["other"], [0.5])
    answer(fake_openai, edit("add", "bring_less", ["c1", "c2", "c3", "c4", "c5"]))

    rpc = reviewed(request)

    [line] = lessons.read().lines
    assert (line.section, line.words) == ("bring_less", QUIETLY)
    evidence = line.evidence
    assert (evidence.seen, evidence.acted, evidence.dismissed) == (4, 0, 0)
    assert sorted(evidence.cards) == sorted(cards), "the unseen card counts for nothing"
    assert evidence.since == (clock.now - timedelta(days=4)).date()
    assert evidence.checked == clock.now.date()
    [record] = log_records()
    assert (record["op"], record["by"]) == ("add", "review")
    [status] = status_lines(rpc, clock)
    assert status["text"] == "Atlas went over what it brought this week: 1 lesson added"
    assert QUIETLY in (status["detail"] or "")


def test_what_the_review_changed_is_learned_and_never_counts_as_an_action(
    fake_openai: FakeOpenAI, clock: MovableClock, request: pytest.FixtureRequest
) -> None:
    left_alone(clock, ["ci-1", "ci-2", "ci-3", "ci-4", "ci-5"], [1, 2, 3, 4, 5])
    answer(fake_openai, edit("add", "bring_less", ["c1", "c2", "c3", "c4"]))

    rpc = reviewed(request)

    page = rpc.call("trail.list")
    assert page["today"]["did"] == 0, "What Atlas did says Atlas took no action today"
    [row] = [record for record in page["records"] if record["kind"] == "learned"]
    assert row["text"] == "Atlas went over what it brought this week: 1 lesson added"
    assert row["link"] == {"to": "settings", "id": None, "tab": "bringing"}
    assert rpc.call("trail.list", {"kind": "did"})["records"] == []


def _not_in_log(clock: MovableClock) -> list[str]:
    left_alone(clock, ["ci-1", "ci-2", "ci-3", "ci-4", "ci-5"], [1, 2, 3, 4, 5])
    return ["c1", "c2", "c3", "c9"]


def _never_seen(clock: MovableClock) -> list[str]:
    left_alone(clock, ["ci-1", "ci-2", "ci-3"], [5, 4, 3])
    at = clock.now.timestamp() - 2 * DAY
    draft(wake_up("ci-4", at=at), at=at)
    left_alone(clock, ["other-1", "other-2"], [1, 0.5])
    return ["c1", "c2", "c3", "c4"]


def _two_threads(clock: MovableClock) -> list[str]:
    left_alone(clock, ["ci-1", "ci-1", "ci-2", "ci-2", "ci-x"], [1, 2, 3, 4, 5])
    return ["c2", "c3", "c4", "c5"]


def _two_days(clock: MovableClock) -> list[str]:
    left_alone(clock, ["ci-1", "ci-2", "ci-3", "ci-4", "ci-x"], [1, 1, 2, 2, 5])
    return ["c2", "c3", "c4", "c5"]


def _one_acted_on(clock: MovableClock) -> list[str]:
    cards = left_alone(clock, ["ci-1", "ci-2", "ci-3", "ci-4", "ci-5"], [1, 2, 3, 4, 5])
    sent(cards[0], at=clock.now.timestamp() - DAY + 7200)
    return ["c1", "c2", "c3", "c4", "c5"]


def _handled_elsewhere(clock: MovableClock) -> list[str]:
    left_alone(clock, ["ci-1", "ci-2", "ci-3", "ci-4", "ci-5"], [1, 2, 3, 4, 5])
    users_reply("ci-1", clock.now.timestamp() - DAY + 7200)
    return ["c1", "c2", "c3", "c4", "c5"]


def _removed_before(clock: MovableClock) -> list[str]:
    left_alone(clock, ["ci-1", "ci-2", "ci-3", "ci-4", "ci-5"], [5, 4, 3, 2, 1])
    now = clock.now
    old = Evidence(date(2026, 9, 1), now.date(), 4, 0, 0, ("old-1",))
    learned([Add("bring_less", QUIETLY, old, "seen and left")], now - timedelta(days=20))
    lessons.edit(
        [Remove(QUIETLY, "I want these")],
        by="page",
        now=now - timedelta(days=2, hours=12),
        forgotten=lambda _: False,
    )
    return ["c1", "c2", "c3", "c4", "c5"]


def _undone_before(clock: MovableClock) -> list[str]:
    """The review added the line and the user pressed Undo on it in This week."""
    left_alone(clock, ["ci-1", "ci-2", "ci-3", "ci-4", "ci-5"], [5, 4, 3, 2, 1])
    now = clock.now
    old = Evidence(date(2026, 9, 1), now.date(), 4, 0, 0, ("old-1",))
    learned([Add("bring_less", QUIETLY, old, "seen and left")], now - timedelta(days=20))
    [added] = lessons.history()
    lessons.undo(
        added.id, by="page", now=now - timedelta(days=2, hours=12), forgotten=lambda _: False
    )
    return ["c1", "c2", "c3", "c4", "c5"]


def _corrected_before(clock: MovableClock) -> list[str]:
    """The user corrected the line's words; the review's original words are theirs no more."""
    left_alone(clock, ["ci-1", "ci-2", "ci-3", "ci-4", "ci-5"], [5, 4, 3, 2, 1])
    now = clock.now
    old = Evidence(date(2026, 9, 1), now.date(), 4, 0, 0, ("old-1",))
    learned([Add("bring_less", QUIETLY, old, "seen and left")], now - timedelta(days=20))
    lessons.edit(
        [Correct(QUIETLY, "The user reads CI failure mail on GitHub itself.")],
        by="page",
        now=now - timedelta(days=2, hours=12),
        forgotten=lambda _: False,
    )
    return ["c1", "c2", "c3", "c4", "c5"]


@pytest.mark.parametrize(
    ("seeded", "reason"),
    [
        (_not_in_log, "unknown_card"),
        (_never_seen, "too_few_cards"),
        (_two_threads, "too_few_threads"),
        (_two_days, "too_few_days"),
        (_one_acted_on, "acted_on"),
        (_handled_elsewhere, "acted_on"),
        (_removed_before, "removed_by_user"),
        (_undone_before, "removed_by_user"),
        (_corrected_before, "removed_by_user"),
    ],
    ids=lambda each: each.__name__.strip("_") if callable(each) else "",
)
def test_code_refuses_a_bring_less_line_its_cards_dont_hold_up(
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    request: pytest.FixtureRequest,
    caplog: pytest.LogCaptureFixture,
    seeded: Any,
    reason: str,
) -> None:
    caplog.set_level(logging.INFO, logger="atlas.api.lessons_review")
    cited = seeded(clock)
    before = file_text()
    answer(fake_openai, edit("add", "bring_less", cited))

    rpc = reviewed(request)

    assert calls(fake_openai), "the review asked"
    assert f"refused add {QUIETLY!r}: {reason}" in caplog.text
    assert file_text() == before, "nothing was learned"
    assert status_lines(rpc, clock) == []


def test_a_line_the_user_removes_while_the_review_thinks_stays_removed(
    fake_openai: FakeOpenAI, clock: MovableClock, request: pytest.FixtureRequest
) -> None:
    now = clock.now
    old = Evidence(date(2026, 9, 1), now.date(), 4, 0, 0, ("old-1",))
    learned([Add("bring_less", QUIETLY, old, "seen and left")], now - timedelta(days=20))
    left_alone(clock, ["ci-1", "ci-2", "ci-3", "ci-4", "ci-5"], [5, 4, 3, 2, 1])
    thinking = Hold()
    fake_openai.reply(
        thinking,
        {"edits": [edit("add", "bring_less", ["c1", "c2", "c3", "c4", "c5"])], "offer": None},
        when=is_lessons_review_call,
    )
    rpc: Rpc = request.getfixturevalue("rpc")
    thinking.wait_reached()

    clock.now += timedelta(minutes=1)
    rpc.call("bringing.remove_lesson", {"line": QUIETLY, "request_key": "k-remove"})
    thinking.release()
    wait_until(lambda: runs_ended() >= 1, "the review's run")

    assert lessons.read().lines == (), "the user's Remove outranks what the review read before it"
    assert [c.was.words for c in lessons.removed_by_user() if c.was] == [QUIETLY]


def test_a_fourth_add_in_one_run_is_refused(
    fake_openai: FakeOpenAI, clock: MovableClock, request: pytest.FixtureRequest
) -> None:
    threads = [f"t{n}" for n in range(1, 6)]
    left_alone(clock, threads, [1, 2, 3, 4, 5])
    cited = ["c1", "c2", "c3", "c4"]
    answer(
        fake_openai,
        *(
            edit("add", "how_to_bring", cited, words=f"Kind {n} mail: bring it in one card.")
            for n in range(1, 5)
        ),
    )

    rpc = reviewed(request)

    assert [line.words for line in lessons.read().lines] == [
        f"Kind {n} mail: bring it in one card." for n in range(1, 4)
    ]
    [status] = status_lines(rpc, clock)
    assert status["text"] == "Atlas went over what it brought this week: 3 lessons added"


def test_a_line_unchecked_for_35_days_lapses_even_in_a_thin_week(
    fake_openai: FakeOpenAI, clock: MovableClock, request: pytest.FixtureRequest
) -> None:
    now = clock.now
    stale = Evidence(date(2026, 8, 1), (now - timedelta(days=36)).date(), 4, 0, 0, ("old-1",))
    fresh = Evidence(date(2026, 8, 1), (now - timedelta(days=10)).date(), 4, 0, 0, ("old-2",))
    learned(
        [
            Add("bring_less", QUIETLY, stale, "seen"),
            Add("bring_less", "Recruiter mail: bring it quietly.", fresh, "seen"),
        ],
        now - timedelta(days=36),
    )

    rpc = reviewed(request)

    assert calls(fake_openai) == []
    assert [line.words for line in lessons.read().lines] == ["Recruiter mail: bring it quietly."]
    lapsed = log_records()[-1]
    assert (lapsed["op"], lapsed["by"], lapsed["why"]) == (
        "remove",
        "review",
        "no fresh evidence for 35 days",
    )
    [status] = status_lines(rpc, clock)
    assert status["text"] == "Atlas went over what it brought this week: 1 lesson removed"


def test_a_lapse_the_user_undid_doesnt_lapse_again_at_the_next_review(
    fake_openai: FakeOpenAI, clock: MovableClock, request: pytest.FixtureRequest
) -> None:
    now = clock.now
    stale = Evidence(date(2026, 8, 1), (now - timedelta(days=37)).date(), 4, 0, 0, ("old-1",))
    learned([Add("bring_less", QUIETLY, stale, "seen")], now - timedelta(days=37))
    learned([Remove(QUIETLY, "no fresh evidence for 35 days")], now - timedelta(days=1))
    rpc = reviewed(request)
    lapse = lessons.history()[-1]
    assert (lapse.op, lapse.by, lessons.read().lines) == ("remove", "review", ())

    rpc.call("bringing.undo", {"change_id": lapse.id})
    review_again(clock)

    assert [line.words for line in lessons.read().lines] == [QUIETLY], "the user put it back"
    assert [record["op"] for record in log_records()] == ["add", "remove", "undo"]


def test_a_run_that_dies_after_writing_writes_nothing_twice(
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    request: pytest.FixtureRequest,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    left_alone(clock, ["ci-1", "ci-2", "ci-3", "ci-4", "ci-5"], [1, 2, 3, 4, 5])
    answer(fake_openai, edit("add", "bring_less", ["c1", "c2", "c3", "c4"]))
    wrote = LessonsReview._write  # pyright: ignore[reportPrivateUsage] - the run dies just after

    def dies(review: LessonsReview, edits: list[Any], now: datetime) -> int:
        wrote(review, edits, now)
        raise RuntimeError("the engine stopped")

    monkeypatch.setattr(LessonsReview, "_write", dies)
    rpc = reviewed(request)
    assert [line.words for line in lessons.read().lines] == [QUIETLY]
    assert len(status_lines(rpc, clock)) == 1, "what it wrote is told by the change itself"

    monkeypatch.setattr(LessonsReview, "_write", wrote)
    review_again(clock)

    assert len(calls(fake_openai)) == 1, "the run again made no second call"
    assert [line.words for line in lessons.read().lines] == [QUIETLY]
    assert [record["op"] for record in log_records()] == ["add"]
    assert len(status_lines(rpc, clock)) == 1


def test_the_review_is_recorded_under_its_own_task_for_usage(
    fake_openai: FakeOpenAI, clock: MovableClock, request: pytest.FixtureRequest
) -> None:
    left_alone(clock, ["ci-1", "ci-2", "ci-3", "ci-4", "ci-5"], [1, 2, 3, 4, 5])
    answer(fake_openai)

    reviewed(request)

    with closing(connect()) as database:
        tasks = [task for (task,) in database.execute("SELECT task FROM usage")]
    assert tasks == ["lessons_review"]
