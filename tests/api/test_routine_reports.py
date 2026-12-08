"""A file a routine's run made is a Routine report in Documents."""

from contextlib import closing
from datetime import UTC, datetime, timedelta

from atlas import config
from atlas.store import execution_cards, published_files, tasks
from atlas.store.db import connect
from tests.api.document_records import (
    atlas_s_own_work,
    card_of_run,
    discussion_of,
    helper_of,
    published,
    routine,
    run_of,
)
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock

RAN = datetime(2026, 10, 9, 3, 30, tzinfo=UTC)


def listed(rpc: Rpc) -> dict[str, dict[str, object]]:
    return {document["id"]: document for document in rpc.call("document.list")["documents"]}


def test_a_file_a_routine_made_is_an_unread_routine_report_named_for_its_routine(
    rpc: Rpc, clock: MovableClock
) -> None:
    config.save_rep_timezone("Asia/Kolkata")
    clock.now = RAN
    pipeline = routine("Pipeline check", RAN)
    run = run_of(pipeline, RAN)
    report = published(run, "Pipeline check.pdf", RAN)
    shown = listed(rpc)[report]
    assert (shown["kind"], shown["title"], shown["made_in"]) == (
        "routine",
        "Pipeline check",
        "Pipeline check",
    )
    assert shown["read_at"] is None
    assert shown["file_id"] == report
    assert shown["task_id"] == run.id
    assert shown["routine_id"] == pipeline
    stamp = rpc.call("document.read", {"id": report})["read_at"]
    assert listed(rpc)[report]["read_at"] == stamp


def test_only_the_newest_report_of_a_name_from_one_routine_is_listed(
    rpc: Rpc, clock: MovableClock
) -> None:
    clock.now = datetime(2026, 10, 11, 3, 30, tzinfo=UTC)
    daily = routine("Pipeline check", RAN)
    monday = published(run_of(daily, RAN), "Pipeline check.pdf", RAN, "Monday")
    tuesday_at = datetime(2026, 10, 10, 3, 30, tzinfo=UTC)
    tuesday = published(run_of(daily, tuesday_at), "Pipeline check.pdf", tuesday_at, "Tuesday")
    other = published(run_of(routine("Renewals", RAN), RAN), "Pipeline check.pdf", RAN, "x")
    shown = listed(rpc)
    assert tuesday in shown and other in shown
    assert monday not in shown


def test_a_routine_run_with_no_file_adds_nothing(rpc: Rpc, clock: MovableClock) -> None:
    clock.now = RAN
    run_of(routine("Pipeline check", RAN), RAN)
    assert [doc for doc in listed(rpc).values() if doc["kind"] == "routine"] == []


def test_recent_runs_link_each_private_report_even_when_the_files_have_the_same_name(
    rpc: Rpc, clock: MovableClock
) -> None:
    clock.now = RAN
    pipeline = routine("Pipeline check", RAN)
    expected: dict[str, str] = {}
    for day, edition in enumerate(("A", "B")):
        at = RAN + timedelta(days=day)
        run = run_of(pipeline, at)
        card_of_run(run, pipeline, at)
        report = published(run, "Pipeline check.md", at, edition, sent=False)
        published(run, "Unattached draft.md", at + timedelta(minutes=1), sent=False)
        with closing(connect()) as database:
            execution_cards.communicate(
                database,
                run.id,
                title=f"Report {edition}",
                text=f"Edition {edition} is ready.",
                category="answer",
                reason="",
                quiet=False,
                prepared_files=[report],
            )
            assert tasks.finish(database, run, "completed", now=at.timestamp())
        expected[run.id] = report
    quiet_at = RAN + timedelta(days=2)
    quiet = run_of(pipeline, quiet_at)
    published(quiet, "Unattached draft.md", quiet_at, sent=False)
    with closing(connect()) as database:
        assert tasks.finish(database, quiet, "completed", now=quiet_at.timestamp())

    clock.now = quiet_at
    detail = next(r for r in rpc.call("routine.list")["routines"] if r["id"] == pipeline)
    assert detail["documents"] == expected
    for task_id, report in expected.items():
        document = rpc.call("document.get", {"id": report})["document"]
        assert (document["file_id"], document["task_id"], document["routine_id"]) == (
            report,
            task_id,
            pipeline,
        )


def test_only_the_files_a_routine_run_gave_the_user_are_reports(
    rpc: Rpc, clock: MovableClock
) -> None:
    clock.now = RAN
    pipeline = routine("Pipeline check", RAN)
    run = run_of(pipeline, RAN)
    card_of_run(run, pipeline, RAN)
    draft = published(run, "Pipeline draft.md", RAN, sent=False)
    report = published(run, "Pipeline check.pdf", RAN, sent=False)
    with closing(connect()) as database:
        execution_cards.communicate(
            database,
            run.id,
            title="Acme moved to Proposal",
            text="Acme moved to Proposal this week.",
            category="answer",
            reason="",
            quiet=False,
            prepared_files=[report],
        )
    shown = listed(rpc)
    assert report in shown
    assert draft not in shown


def test_recent_runs_keep_their_own_reports_not_files_from_a_later_discussion(
    rpc: Rpc, clock: MovableClock
) -> None:
    clock.now = RAN
    pipeline = routine("Pipeline check", RAN)
    first = run_of(pipeline, RAN)
    card_of_run(first, pipeline, RAN)
    original = published(first, "Pipeline check.md", RAN, "Original")
    next_day = RAN + timedelta(days=1)
    second = run_of(pipeline, next_day)
    helper = helper_of(second, next_day)
    delegated = published(helper, "Pipeline check.md", next_day, "Written by a helper")
    later = RAN + timedelta(days=2)
    discussion = discussion_of(first, later)
    revision = published(discussion, "Revised pipeline check.md", later, "From the discussion")
    with closing(connect()) as database:
        for task, at in ((first, RAN), (helper, next_day), (second, next_day), (discussion, later)):
            assert tasks.finish(database, task, "completed", now=at.timestamp())
    clock.now = later

    def links() -> dict[str, str]:
        return next(r for r in rpc.call("routine.list")["routines"] if r["id"] == pipeline)[
            "documents"
        ]

    assert links() == {first.id: original, second.id: delegated}
    assert listed(rpc)[revision]["task_id"] == first.id
    with closing(connect()) as database:
        assert published_files.delete(database, original)
    assert links() == {second.id: delegated}
    assert rpc.call("document.get", {"id": revision})["document"]["id"] == revision


def test_a_file_a_briefs_run_made_is_no_routine_report(rpc: Rpc, clock: MovableClock) -> None:
    clock.now = RAN
    morning = routine("Morning brief", RAN, routine_id="brief:morning")
    made = published(run_of(morning, RAN), "Notes.md", RAN)
    assert made not in listed(rpc)


def test_a_routine_report_is_listed_seven_days_and_still_opens_after(
    rpc: Rpc, clock: MovableClock
) -> None:
    config.save_rep_timezone("Asia/Kolkata")
    clock.now = RAN
    report = published(run_of(routine("Pipeline check", RAN), RAN), "Pipeline check.pdf", RAN)
    clock.now = datetime(2026, 10, 15, 18, 0, tzinfo=UTC)
    assert report in listed(rpc)
    clock.now = datetime(2026, 10, 15, 18, 31, tzinfo=UTC)
    assert report not in listed(rpc)
    assert rpc.call("document.get", {"id": report})["document"]["kind"] == "routine"


def test_a_file_atlas_s_own_work_made_is_listed_named_for_its_card_unread_until_opened(
    rpc: Rpc, clock: MovableClock
) -> None:
    clock.now = RAN
    work = atlas_s_own_work("Halvorsen and Lumen: two promised sends due Friday", RAN)
    made = published(work, "Commitments this week - 9 Oct 2026.md", RAN)
    shown = listed(rpc)[made]
    assert (shown["kind"], shown["made_in"], shown["read_at"]) == (
        "atlas",
        "Halvorsen and Lumen: two promised sends due Friday",
        None,
    )
    assert shown["task_id"] == work.id
    stamp = rpc.call("document.read", {"id": made})["read_at"]
    assert listed(rpc)[made]["read_at"] == stamp
