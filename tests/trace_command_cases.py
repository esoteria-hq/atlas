"""What the `atlas trace` and `atlas rerun` tests share: a chat sent through the engine, the
command run as its own process, and seeded runs."""

import asyncio
import contextlib
import io
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest

from atlas import config
from atlas.api.app import create_app
from atlas.api.write_up_parts import WriteUpReader
from atlas.harness.openai_transport import OpenAITransport
from atlas.one_off_tasks import OneOffTasks
from atlas.side_model import SideModel
from atlas.store import runs, trace_outbox
from atlas.store.db import connect
from atlas.store.sessions import create_session
from atlas.store.usage import Usage
from atlas.store.write_ups import Unread
from tests.api import trail_records as seed
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.side_calls import is_write_up_parts_call

NOW = datetime(2026, 10, 9, 15, 0, tzinfo=UTC)
ANSWER = ToolCall("SendToUser", {"content": "March.", "end_turn": True})


def chat(fake_openai: FakeOpenAI, *messages: str) -> str:
    """Send each message in one new chat through the engine; returns the session's id."""
    with (
        rep_client(create_app(openai=fake_openai.client(), clock=lambda: NOW)) as client,
        client.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        session_id: str = rpc.call("session.create")["session_id"]
        for message in messages:
            rpc.submit(session_id, message)
    return session_id


def atlas_subprocess(home: Path, *arguments: str) -> str:
    """Run `atlas <arguments>` as its own subprocess on `home`; returns what it printed."""
    done = subprocess.run(
        [sys.executable, "-c", "from atlas.cli import main; main()", *arguments],
        capture_output=True,
        text=True,
        check=True,
        env={**os.environ, "ATLAS_HOME": str(home)},
    )
    return done.stdout


def _run_cli_in_process(home: Path, arguments: tuple[str, ...]) -> tuple[int, str, str]:
    from atlas.cli import main as cli_main

    stdout_buf, stderr_buf = io.StringIO(), io.StringIO()
    old_home = os.environ.get("ATLAS_HOME")
    os.environ["ATLAS_HOME"] = str(home)
    code = 0
    try:
        with contextlib.redirect_stdout(stdout_buf), contextlib.redirect_stderr(stderr_buf):
            try:
                cli_main(list(arguments))
            except SystemExit as exc:
                raw = exc.code
                if raw is None:
                    code = 0
                elif isinstance(raw, int):
                    code = raw
                else:
                    stderr_buf.write(f"{raw}\n")
                    code = 1
    finally:
        if old_home is None:
            os.environ.pop("ATLAS_HOME", None)
        else:
            os.environ["ATLAS_HOME"] = old_home
    return code, stdout_buf.getvalue(), stderr_buf.getvalue()


def atlas(home: Path, *arguments: str) -> str:
    """Run `atlas <arguments>` on `home`; returns what it printed."""
    code, out, err = _run_cli_in_process(home, arguments)
    if code != 0:
        raise subprocess.CalledProcessError(code, ["atlas", *arguments], output=out, stderr=err)
    return out


def woke(session_id: str, outcome: str, reason: str) -> str:
    """A Wake-up's run that ended waiting on an answer at 15:00:09 and came to `outcome`."""
    with closing(connect()) as database:
        create_session(database, session_id, source="event", model="gpt-6-luna", now=0)
        running = runs.begin(
            database,
            session_id=session_id,
            task_id=None,
            trigger="event",
            toolset="wake_up",
            surface=None,
            prompt_version="v1",
            model="gpt-6-luna",
            now=NOW.timestamp(),
        )
        runs.end(
            database,
            running.id,
            ending="waiting",
            detail="answer",
            usage=Usage(),
            now=NOW.timestamp() + 9,
        )
        runs.concluded(database, running.id, outcome, reason)
    return session_id


def write_up_read(fake_openai: FakeOpenAI) -> None:
    """A meeting's write-up read into parts at NOW: a side call outside any run."""
    fake_openai.reply(
        '{"summary": "Priya takes it to the board.", "decisions": [], "risks": [],'
        ' "promises": [], "moments": []}',
        when=is_write_up_parts_call,
    )
    with closing(connect()) as database:
        transport = OpenAITransport(
            fake_openai.client(),
            model=config.language_model().model,
            profile="test",
            database=database,
        )
        reader = WriteUpReader(database, SideModel(transport, "low"), lambda: NOW, OneOffTasks())
        write_up = seed.brief(database, "Acme call", now=NOW.timestamp(), body="## Outcome")
        asyncio.run(reader.read(Unread(write_up, "m1", "## Outcome\nPriya takes it.", [])))
        assert [row[0] for row in database.execute("SELECT task FROM usage")] == ["write_up"]


def refused_copy(fake_openai: FakeOpenAI) -> None:
    """A chat whose Trace Langfuse refused as malformed."""
    fake_openai.reply(ANSWER)
    chat(fake_openai, "When does Acme renew?")
    with closing(connect()) as database:
        [waiting] = trace_outbox.due(database, now=NOW.timestamp(), limit=1)
        trace_outbox.refuse(database, waiting, "Langfuse answered 400: bad", now=NOW.timestamp())


def at_hour(hour: int, minute: int = 0) -> float:
    return datetime(2026, 11, 10, hour, minute, tzinfo=UTC).timestamp()


def ran_at(database: sqlite3.Connection, session_id: str, at: float) -> str:
    """A chat run of the session that started at `at` and answered."""
    if database.execute("SELECT 1 FROM sessions WHERE id = ?", (session_id,)).fetchone() is None:
        create_session(database, session_id, source="chat", model="gpt-6-luna", now=at)
    running = runs.begin(
        database,
        session_id=session_id,
        task_id=None,
        trigger="chat",
        toolset="chat",
        surface="chat",
        prompt_version="v1",
        model="gpt-6-luna",
        now=at,
    )
    runs.end(database, running.id, ending="answered", detail=None, usage=Usage(), now=at + 9)
    return running.id


@pytest.fixture
def dana(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, isolated_home: Path) -> Path:
    """The server's profiles, dana's with a chat run at 13:00, 14:30, 15:30 and 16:30 on
    2026-11-10, each in a session named for its time; returns the profiles' root."""
    root = tmp_path / "profiles"
    monkeypatch.setenv("ATLAS_HOME", str(root / "dana" / ".atlas"))
    with closing(connect()) as database:
        for hour, minute in ((13, 0), (14, 30), (15, 30), (16, 30)):
            ran_at(database, f"at-{hour}{minute:02}", at_hour(hour, minute))
    monkeypatch.setenv("ATLAS_HOME", str(isolated_home))
    return root


def sessions_listed(printed: str) -> list[str]:
    return [
        line.split("session ")[1].split()[0] for line in printed.splitlines() if "session " in line
    ]


def refused(home: Path, *arguments: str) -> tuple[int, str]:
    """Run `atlas <arguments>` expecting a refusal; returns its exit status and what it said."""
    code, _out, err = _run_cli_in_process(home, arguments)
    return code, err


def of_dana(root: Path) -> tuple[str, ...]:
    """The options that read dana's profile under `root`."""
    return ("--rep", "dana", "--profiles-root", str(root))  # allow-word: rep - the option's name
