"""Help, Save a debug report…: the desktop posts its log, and the open chat when the user includes
it, and the engine answers with the report as one zip, keeping nothing. Only the profile's token
reaches it."""

import gzip
import io
import zipfile

from fastapi.testclient import TestClient

from atlas import paths
from atlas.api.debug_reports import MAX_LOGS_BYTES
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

DESKTOP = {"X-Atlas-Client-Version": "0.1.10", "Content-Type": "application/gzip"}
PLANTED = "acme-planted-9f8e7d6c5b4a"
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
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, f"When does the Acme pilot end? Their key is {PLANTED}")

    assert browser.post(f"/client/debug-report?session={session}", content=LOG).status_code == 401
    response = client.post(f"/client/debug-report?session={session}", content=LOG, headers=DESKTOP)

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/zip"
    files = opened(response.content)
    assert {"README.txt", "trace.txt", "trace.json", "desktop.log"} <= files.keys()
    assert "When does the Acme pilot end?" in files["trace.txt"]
    assert "The Acme pilot ends Friday." in files["trace.txt"]
    assert "Atlas started" in files["desktop.log"]
    assert f"session {session}" in files["README.txt"]
    assert "what Atlas read for it" in files["README.txt"]
    for name, text in files.items():
        assert PLANTED not in text, name
    assert not paths.desktop_logs_dir().exists(), "the report keeps nothing on the engine"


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
