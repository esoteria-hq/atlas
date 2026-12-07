"""Help, Save a debug report…: the desktop posts its log, and the open chat when the user
includes it, and the engine answers with the report as one zip, keeping nothing."""

import gzip
import io
import json
import sqlite3
import threading
import zipfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from atlas import debug_report, paths
from atlas.api.debug_reports import MAX_LOGS_BYTES
from atlas.store import db, run_search, runs, sessions, traces
from atlas.store.sessions import Session
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import HANG_GUARD

DESKTOP = {"X-Atlas-Client-Version": "0.1.10", "Content-Type": "application/gzip"}
PLANTED = "acme-planted-9f8e7d6c5b4a"
MADE = datetime(2026, 12, 3, 14, 2, tzinfo=UTC)
LOG = gzip.compress(f"2026-12-03T09:00:00.000Z info [main] Atlas started, key {PLANTED}\n".encode())


def opened(report: bytes) -> dict[str, str]:
    with zipfile.ZipFile(io.BytesIO(report)) as archive:
        return {name: archive.read(name).decode(errors="replace") for name in archive.namelist()}


def test_a_report_with_the_chat_holds_its_trace_and_the_desktops_log_masked(
    client: TestClient, browser: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    paths.key_file().write_text(f"ACME_SERVICE_TOKEN={PLANTED}\n")
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "The Acme pilot ends Friday.", "end_turn": True})
    )
    fake_openai.reply(ToolCall("SendToUser", {"content": "It starts Monday.", "end_turn": True}))
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, f"When does the Acme pilot end? Their key is {PLANTED}")
    rpc.submit(session, "And when does it start?")

    asked = f"/client/debug-report?session={session}&words=1"
    assert browser.post(asked, content=LOG).status_code == 401
    response = client.post(asked, content=LOG, headers=DESKTOP)

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/zip"
    files = opened(response.content)
    assert {"README.txt", "trace.txt", "trace.json", "desktop.log"} <= files.keys()
    assert "When does the Acme pilot end?" in files["trace.txt"]
    assert "The Acme pilot ends Friday." in files["trace.txt"]
    assert "It starts Monday." in files["trace.txt"]
    exported = json.loads(files["trace.json"])
    assert exported["session"] == session
    assert [len(run["calls"]) > 0 for run in exported["runs"]] == [True, True]
    assert "And when does it start?" in json.dumps(exported["runs"][1])
    assert "Atlas started" in files["desktop.log"]
    assert f"session {session}" in files["README.txt"]
    assert "what Atlas read for it" in files["README.txt"]
    for name, text in files.items():
        assert PLANTED not in text, name
    assert not paths.desktop_logs_dir().exists(), "the report keeps nothing on the engine"


def test_a_report_with_the_chat_holds_what_atlas_did_and_none_of_its_words_unless_asked(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "The Acme pilot ends Friday.", "end_turn": True})
    )
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "When does the Acme pilot end? Dana's email says so.")
    with closing(db.open_database()) as database:
        (run,) = run_search.found(
            database, run_search.Search(session_id=session), limit=1, from_start=False
        )

    response = client.post(f"/client/debug-report?session={session}", content=LOG, headers=DESKTOP)

    assert response.status_code == 200
    files = opened(response.content)
    for name in ("trace.txt", "trace.json"):
        assert run.id in files[name] and "SendToUser" in files[name], files[name]
        assert "Acme" not in files[name] and "Dana" not in files[name], files[name]
    assert "without its words" in files["README.txt"]
    assert "Acme" not in files["README.txt"]


def test_a_report_without_words_leaves_out_how_atlas_said_a_run_ended(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply(ToolCall("SendToUser", {"content": "Noted.", "end_turn": True}))
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Note the pilot")
    with closing(db.open_database()) as database:
        (run,) = run_search.found(
            database, run_search.Search(session_id=session), limit=1, from_start=False
        )
        runs.concluded(database, run.id, "quiet", "Told Dana the Acme pilot ends Friday")

    response = client.post(f"/client/debug-report?session={session}", content=LOG, headers=DESKTOP)

    files = opened(response.content)
    for name in ("trace.txt", "trace.json"):
        assert run.id in files[name] and "quiet" in files[name], files[name]
        assert "Acme" not in files[name] and "Dana" not in files[name], files[name]


def test_a_report_without_words_keeps_a_provider_errors_status_and_code_but_not_its_text(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.fail(
        400, "invalid_request_error", "Your message about the Acme pilot was too long."
    )
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "When does the Acme pilot end?")

    response = client.post(f"/client/debug-report?session={session}", content=LOG, headers=DESKTOP)

    files = opened(response.content)
    for name in ("trace.txt", "trace.json"):
        assert "400" in files[name] and "invalid_request_error" in files[name], files[name]
        assert "Acme" not in files[name] and "too long" not in files[name], files[name]


def test_the_app_is_answered_while_a_report_reads_a_long_chats_trace(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_openai.reply(ToolCall("SendToUser", {"content": "Noted.", "end_turn": True}))
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Note the Acme pilot")
    reading, answered = threading.Event(), threading.Event()
    answered_while_reading: list[bool] = []
    read = debug_report.chat_trace

    def held(
        database: sqlite3.Connection, found: Session, key_file: Path, *, words: bool
    ) -> debug_report.Chat:
        reading.set()
        answered_while_reading.append(answered.wait(HANG_GUARD))
        return read(database, found, key_file, words=words)

    monkeypatch.setattr(debug_report, "chat_trace", held)
    with ThreadPoolExecutor(1) as making:
        made = making.submit(
            client.post,
            f"/client/debug-report?session={session}&words=1",
            content=LOG,
            headers=DESKTOP,
        )
        assert reading.wait(HANG_GUARD), "the report never read the chat's Trace"
        listed = rpc.call("session.list")["sessions"]
        answered.set()
        response = made.result()

    assert answered_while_reading == [True], "the chat list waited for the chat's Trace"
    assert session in [chat["id"] for chat in listed]
    assert response.status_code == 200
    assert "Note the Acme pilot" in opened(response.content)["trace.txt"]


def chat_of(rpc: Rpc, fake_openai: FakeOpenAI, asks: list[str]) -> tuple[str, list[str]]:
    session = rpc.call("session.create")["session_id"]
    for ask in asks:
        fake_openai.reply(ToolCall("SendToUser", {"content": f"Done: {ask}", "end_turn": True}))
        rpc.submit(session, ask)
    with closing(db.open_database()) as database:
        newest = run_search.found(
            database, run_search.Search(session_id=session), limit=len(asks), from_start=False
        )
    return session, [run.id for run in newest]


def report_of(session: str, most_bytes: int) -> dict[str, str]:
    with closing(db.open_database()) as database:
        found = sessions.find_session(database, session)
        assert found is not None
        chat = debug_report.chat_trace(
            database, found, paths.key_file(), most_bytes=most_bytes, words=True
        )
    places = debug_report.Places.here()
    return opened(debug_report.built(made=MADE, chat=chat, desktop_log=None, places=places))


def trace_size(run_ids: list[str]) -> int:
    with closing(db.open_database()) as database:
        return sum(traces.run_size(database, run_id) for run_id in run_ids)


def test_a_long_chats_report_holds_its_newest_runs_that_fit_oldest_first(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    session, (third, second, first) = chat_of(
        rpc, fake_openai, ["Look up Acme", "Draft the Acme reply", "Send it to Dana"]
    )

    files = report_of(session, most_bytes=trace_size([third, second]))

    text = files["trace.txt"]
    assert first not in text
    assert second in text and third in text
    assert text.index(second) < text.index(third), "oldest first"
    exported = json.loads(files["trace.json"])
    assert [run["run"]["id"] for run in exported["runs"]] == [second, third]
    assert "the newest 2 of the chat's 3 runs" in files["README.txt"]
    assert "Older runs are left out" in files["README.txt"]


def test_a_report_holds_every_run_of_a_chat_that_fits(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    session, (second, first) = chat_of(rpc, fake_openai, ["Look up Acme", "Draft the reply"])

    files = report_of(session, most_bytes=debug_report.TRACE_BYTES)

    exported = json.loads(files["trace.json"])
    assert [run["run"]["id"] for run in exported["runs"]] == [first, second]
    assert "all 2 of the chat's runs" in files["README.txt"]
    assert "left out" not in files["README.txt"].split("In this report:")[0]


def test_a_newest_run_too_big_alone_goes_in_as_its_text_cut_in_the_middle(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    session, (newest, older) = chat_of(rpc, fake_openai, ["Look up Acme", "Draft the reply"])
    most_bytes = 4_000
    assert trace_size([newest]) > most_bytes

    files = report_of(session, most_bytes=most_bytes)

    text = files["trace.txt"]
    assert "trace.json" not in files
    assert newest in text.splitlines()[0], "the run's start stays"
    assert older not in text
    assert "Done: Draft the reply" in text, "the run's end stays"
    assert "left out here" in text
    assert len(text.encode()) <= most_bytes + 200
    said = files["README.txt"]
    assert "the newest of the chat's 2 runs" in said
    assert "trace.json (the chat's Trace as JSON" in said and "that run alone" in said


def test_a_report_without_a_chat_or_a_log_says_why_each_is_missing(client: TestClient) -> None:
    response = client.post("/client/debug-report", content=b"", headers=DESKTOP)

    assert response.status_code == 200
    files = opened(response.content)
    assert "trace.txt" not in files and "desktop.log" not in files
    said = files["README.txt"]
    assert "trace.txt (the chat's Trace as text" in said and "no chat was included" in said
    assert "the desktop sent no log" in said


def test_an_unknown_chat_too_big_a_log_or_one_not_gzipped_is_refused(
    client: TestClient,
) -> None:
    unknown = client.post("/client/debug-report?session=no-such-chat", content=LOG, headers=DESKTOP)
    too_big = client.post(
        "/client/debug-report", content=b"\x1f\x8b" + b"x" * MAX_LOGS_BYTES, headers=DESKTOP
    )
    plain = client.post("/client/debug-report", content=b"a log line\n", headers=DESKTOP)
    cut_short = client.post("/client/debug-report", content=LOG[:12], headers=DESKTOP)

    assert [r.status_code for r in (unknown, too_big, plain, cut_short)] == [404, 413, 400, 400]
