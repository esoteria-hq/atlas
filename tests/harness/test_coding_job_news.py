"""The chat's coding jobs its Task note names: those not archived, the newest few."""

import sqlite3
from contextlib import closing

from atlas.coding_job_results import Result
from atlas.harness.coding_job_news import NAMED_IN_THE_NOTE, in_the_chat, take
from atlas.store import coding_jobs, sessions, tasks
from atlas.store.coding_jobs import Job
from atlas.store.db import connect
from atlas.store.sessions import Message


def _chat_with_jobs(database: sqlite3.Connection, count: int) -> None:
    sessions.create_session(database, "s-1", source="chat", model="m", now=1.0)
    said = sessions.add_message(database, "s-1", Message("user", "Fix the site"), now=1.0)
    task = tasks.begin(
        database,
        session_id="s-1",
        message_id=said,
        instruction="Fix the site",
        trigger="chat",
        toolset="chat",
        owner="test",
        now=1.0,
    )
    for number in range(1, count + 1):
        job = Job(
            f"job-{number}",
            task.id,
            "atlas",
            "cloud_computer",
            "acme/site",
            f"Fix {number}",
            None,
            float(number),
            None,
        )
        coding_jobs.started(database, job, give_up_at=3600.0)


def test_an_archived_job_is_left_out_of_the_note() -> None:
    with closing(connect()) as database:
        _chat_with_jobs(database, 2)
        coding_jobs.archived(database, "job-1", at=5.0)

        note = in_the_chat(database, "s-1")

        assert "- job-2: Fix 2 (starting)" in note
        assert "job-1" not in note


def test_a_chat_whose_jobs_are_all_archived_names_none() -> None:
    with closing(connect()) as database:
        _chat_with_jobs(database, 1)
        coding_jobs.archived(database, "job-1", at=5.0)

        assert in_the_chat(database, "s-1") == ""


def test_the_note_names_the_newest_jobs_and_says_how_many_older_ones_list_finds() -> None:
    with closing(connect()) as database:
        _chat_with_jobs(database, NAMED_IN_THE_NOTE + 3)

        lines = in_the_chat(database, "s-1").splitlines()

        named = [line for line in lines if line.startswith("- job-")]
        assert len(named) == NAMED_IN_THE_NOTE
        assert named[0].startswith("- job-4:")
        assert named[-1].startswith(f"- job-{NAMED_IN_THE_NOTE + 3}:")
        assert "- and 3 older; CodingAgent list finds them" in lines


def test_a_jobs_end_is_told_in_one_line_worded_as_the_model_reads_it() -> None:
    with closing(connect()) as database:
        _chat_with_jobs(database, 1)
        coding_jobs.observed(database, "job-1", Result("done", summary="Tests pass."), now=5.0)
        job = coding_jobs.find(database, "job-1")
        assert job is not None

        assert take(database, job.task_id) == [
            "[Coding job “Fix 1” (job_id job-1, Atlas's coding agent) ended: done."
            "\nNo commits.\nIts summary:\nTests pass."
            "\nIf you tell the user about it, list its job_id in SendToUser coding_jobs, so its"
            " card shows under your words.]"
        ]
