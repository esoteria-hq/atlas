"""What a chat message says of its coding jobs: it carries the job's card, and never its id or
folders (`coding_job_mentions`)."""

import asyncio
import hashlib
import json
import sqlite3
from contextlib import closing
from dataclasses import replace

from atlas.coding_agent_kinds import CLOUD_COMPUTER, MAC, Place
from atlas.coding_job_results import Result
from atlas.harness import coding_job_news
from atlas.memory.store import MemoryStore
from atlas.store import coding_jobs, published_files, sessions, tasks
from atlas.store.coding_jobs import Job
from atlas.store.db import connect
from atlas.store.display_metadata import DisplayMetadata
from atlas.store.sessions import Message, StoredNote, ToolCall
from atlas.tools.registry import ToolContext
from atlas.tools.send_to_user import send_to_user
from atlas.tools.tool_context import RunContext

JOB = "job-6d30ecdca95c6c34ae2b46b3"
TITLE = "Build a wc-style line, word and character counter in Python"


def _chat_with_a_job(database: sqlite3.Connection, *, place: Place = CLOUD_COMPUTER) -> ToolContext:
    sessions.create_session(database, "s-1", source="chat", model="m", now=1.0)
    sessions.add_message(database, "s-1", Message("user", "Build me a wc tool."), now=1.0)
    launch = ToolCall(
        "call-launch",
        "CallDynamicTool",
        json.dumps({"namespace": "cloud-computer", "toolName": "CodingAgent"}),
    )
    said = sessions.add_message(
        database, "s-1", Message("assistant", "", tool_calls=[launch]), now=2.0
    )
    launched = Message(
        "tool", json.dumps({"job_id": JOB}), tool_call_id="call-launch", tool_name="CodingAgent"
    )
    sessions.add_message(database, "s-1", launched, now=2.0)
    task = tasks.begin(
        database,
        session_id="s-1",
        message_id=said,
        instruction="Build me a wc tool.",
        trigger="chat",
        toolset="chat",
        owner="test",
        now=2.0,
    )
    job = Job(JOB, task.id, "atlas", place, "", TITLE, None, 2.0, None, tool_call_id="call-launch")
    coding_jobs.started(database, job, give_up_at=3600.0)
    return ToolContext("s-1", MemoryStore(), database, run_state=RunContext(trigger="chat"))


def _send(context: ToolContext, content: str, **more: object) -> dict[str, object]:
    return json.loads(asyncio.run(send_to_user({"content": content, **more}, context)))


def test_a_file_sent_with_words_about_the_job_goes_when_it_lists_the_job() -> None:
    with closing(connect()) as database:
        context = _chat_with_a_job(database)
        job = coding_jobs.find(database, JOB)
        task = tasks.find(database, job.task_id) if job else None
        assert task is not None
        readme = b"# wc\n"
        made = published_files.publish(
            database,
            task_id=task.id,
            session_id="s-1",
            name="README.md",
            content=readme,
            digest=hashlib.sha256(readme).hexdigest(),
            now=3.0,
        )

        sent = _send(
            replace(context, run_state=replace(context.run_state, task=task)),
            "The README the job wrote.",
            type="attachment",
            url=made.id,
            coding_jobs=[JOB],
        )

        assert sent == {"sent": True, "coding_jobs": [JOB]}


def test_a_message_holding_a_mac_jobs_temporary_folder_sends_nothing() -> None:
    with closing(connect()) as database:
        context = _chat_with_a_job(database, place=MAC)

        for folder in ("/private/tmp/atlas-6d30ecdca95c", "/tmp/atlas-6d30ecdca95c/opencode"):
            refused = _send(context, f"Temp directory: {folder}", coding_jobs=[JOB])

            assert "a coding job's id or folder" in str(refused.get("error")), folder


def _next_turn(database: sqlite3.Connection, words: str, *, hidden: bool = False) -> int:
    shown = DisplayMetadata(hidden=True, from_atlas=True) if hidden else DisplayMetadata()
    return sessions.add_message(
        database, "s-1", Message("user", words, display_metadata=shown), now=10.0
    )


def test_the_job_in_a_turn_that_did_no_coding_work_is_any_job() -> None:
    with closing(connect()) as database:
        context = _chat_with_a_job(database)
        _next_turn(database, "Draft a note to Dana Lee congratulating her on the move to Acme.")

        sent = _send(context, "This leans on the job move itself rather than shared history.")

        assert sent == {"sent": True}


def test_a_coding_job_or_its_title_counts_in_any_turn() -> None:
    with closing(connect()) as database:
        context = _chat_with_a_job(database)
        _next_turn(database, "Draft a note to Dana Lee congratulating her on the move to Acme.")

        for words in (f"{TITLE} is still running.", "The coding job is still running."):
            refused = _send(context, words)

            assert "coding_jobs doesn't list it" in str(refused.get("error")), words


def test_the_job_in_a_turn_that_asked_after_the_job_goes_with_its_card() -> None:
    with closing(connect()) as database:
        context = _chat_with_a_job(database)
        _next_turn(database, "how's it going?")
        asked = ToolCall(
            "call-get",
            "CallDynamicTool",
            json.dumps({"namespace": "cloud-computer", "toolName": "CodingAgent"}),
        )
        sessions.add_message(
            database, "s-1", Message("assistant", "", tool_calls=[asked]), now=11.0
        )
        got = Message(
            "tool", json.dumps({"job_id": JOB}), tool_call_id="call-get", tool_name="CodingAgent"
        )
        sessions.add_message(database, "s-1", got, now=11.0)

        sent = _send(context, "Still working: the job is on its license pass now.")

        assert sent == {"sent": True, "coding_jobs": [JOB]}


def test_the_job_in_a_turn_woken_by_the_jobs_end_goes_with_its_card() -> None:
    with closing(connect()) as database:
        context = _chat_with_a_job(database)
        coding_jobs.observed(database, JOB, Result("done", summary="15 tests pass."), now=5.0)
        woke = _next_turn(database, "A coding job has ended.", hidden=True)
        job = coding_jobs.find(database, JOB)
        assert job is not None
        news = coding_job_news.take(database, job.task_id)
        assert news, "the job's end is news to its task"
        told = StoredNote(evidence="\n\n".join(news), trusted=coding_job_news.WOKEN)
        sessions.add_note(database, woke, told, now=10.0)

        sent = _send(context, "The job is done: all 15 tests pass.")

        assert sent == {"sent": True, "coding_jobs": [JOB]}


def _a_second_job(database: sqlite3.Connection) -> str:
    first = coding_jobs.find(database, JOB)
    assert first is not None
    other = Job(
        "job-0a1b2c3d4e5f60718293a4b5",
        first.task_id,
        "atlas",
        CLOUD_COMPUTER,
        "",
        "Lint",
        None,
        3.0,
        None,
    )
    coding_jobs.started(database, other, give_up_at=3600.0)
    return other.job_id


def test_the_job_whose_end_a_tool_results_news_told_goes_with_its_card_and_no_other() -> None:
    with closing(connect()) as database:
        context = _chat_with_a_job(database)
        other = _a_second_job(database)
        coding_jobs.observed(database, JOB, Result("done", summary="15 tests pass."), now=5.0)
        _next_turn(database, "Keep going on the counter.")
        step = ToolCall("call-read", "ReadFile", "{}")
        sessions.add_message(database, "s-1", Message("assistant", "", tool_calls=[step]), now=11.0)
        read = sessions.add_message(
            database,
            "s-1",
            Message("tool", "{}", tool_call_id="call-read", tool_name="ReadFile"),
            now=11.0,
        )
        job = coding_jobs.find(database, JOB)
        assert job is not None
        for line in coding_job_news.take(database, job.task_id):
            sessions.add_note(database, read, StoredNote(news=line), now=11.0)

        sent = _send(context, "The job is done: all 15 tests pass.")

        assert sent == {"sent": True, "coding_jobs": [JOB]}
        assert other not in json.dumps(sent)
