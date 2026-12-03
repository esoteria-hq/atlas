"""While Forget everything runs, none of the engine's own background work runs: with all of it
started (every concern `atlas serve` runs, the apps' watch and first discovery), a meeting
recording's transcript and a Rolodex page's overview in flight, the only engine coroutines alive
partway through are the request
asking for Forget everything, the sockets', and the supervisor of each loop, waiting for Forget
everything to finish. A loop or a one-off task started any other way (a bare task, outside
`BackgroundLoops` and its `one_offs`) would go on reading and keep what it read; this fails naming
it (docs/adr/2026-11-09-forget-everything-holds-new-work.md,
docs/adr/2026-11-09-engine-services-declare-what-they-need.md)."""

import asyncio
import hashlib
from collections.abc import Sequence
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

import atlas
from atlas.api.own_work import ALL_OWN_WORK
from atlas.store import forget_everything
from atlas.store.forgetting import Forgetting, Phase, Step
from atlas.store.rolodex_pages import Change, write
from atlas.voice.meeting_stt import MeetingTranscript
from tests.api.conftest import FakeMeetingTranscriber
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI, Hold
from tests.fakes.fake_typesafe import FakeTypeSafe
from tests.fakes.side_calls import is_page_overview_call
from tests.waits import until

PAGE = "people/raj-mehta.md"
RAJ = """---
kind: person
name: Raj Mehta
handles: [raj@northwind.com]
updated: 2026-10-23
---

# Raj Mehta

Raj runs procurement at Northwind.

Uncertainties: none.
"""

ENGINE = str(Path(atlas.__file__).parent)

# The engine's coroutines that may be alive while Forget everything runs, by their file in the
# engine and qualified name: the supervisor of each loop, waiting for it to finish, and the
# socket answering its request.
ALLOWED = {
    ("api/background_loops.py", "BackgroundLoops._supervise"),
    ("api/ws.py", "websocket_router.<locals>.websocket"),
    ("api/ws.py", "_write"),
    ("api/ws.py", "_answer_into"),
}


@pytest.fixture
def app_options(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    # The engine's own Device reads files from HOME: an empty stand-in, never the developer's.
    monkeypatch.setenv("HOME", str(tmp_path / "stand-in-home"))
    return {
        "observe_sources": True,
        "discover_mail": True,
        "run_briefs": True,
        "own_work": ALL_OWN_WORK,
        "decider": FakeTypeSafe(),
    }


class _Transcribing(FakeMeetingTranscriber):
    """A transcript that is still being made whenever anyone looks."""

    async def transcribe(
        self,
        audio: Path,
        speakers: list[dict[str, Any]],
        asides: list[dict[str, Any]],
        *,
        keyterms: Sequence[str] = (),
    ) -> MeetingTranscript:
        self.calls.append(await asyncio.to_thread(audio.read_bytes))
        await asyncio.Event().wait()
        raise AssertionError("never transcribed")


@pytest.fixture
def meeting_transcriber() -> FakeMeetingTranscriber:
    return _Transcribing()


@pytest.fixture
def running(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The engine's own coroutines alive partway through Forget everything, each by where it
    waits, once it has run."""
    alive: list[str] = []

    async def look(_forgetting: Forgetting) -> None:
        for task in asyncio.all_tasks():
            if task is asyncio.current_task() or task.done():
                continue
            coroutine = task.get_coro()
            code = getattr(coroutine, "cr_code", None)
            if code is None or not code.co_filename.startswith(ENGINE):
                continue
            where = str(Path(code.co_filename).relative_to(ENGINE))
            if (where, code.co_qualname) not in ALLOWED:
                alive.append(f"{code.co_qualname} ({code.co_filename}:{code.co_firstlineno})")

    monkeypatch.setattr(
        forget_everything,
        "DECLARED",
        (*forget_everything.DECLARED, Step("look", Phase.BEFORE_THE_SESSIONS, look)),
    )
    return alive


def test_no_background_work_of_the_engine_runs_while_forget_everything_does(
    rpc: Rpc,
    client: TestClient,
    fake_openai: FakeOpenAI,
    meeting_transcriber: FakeMeetingTranscriber,
    running: list[str],
) -> None:
    # A page read asks for its overview, whose call waits partway.
    write([Change(PAGE, RAJ)], by="atlas", why="reading")
    overview = Hold()
    fake_openai.reply(
        overview,
        '{"who": "Raj runs procurement.", "standing": [], "next": null, "sections": []}',
        when=is_page_overview_call,
    )
    assert rpc.call("rolodex.page", {"path": PAGE})["page"] is not None
    overview.wait_reached()

    recording_id = str(uuid4())
    rpc.call(
        "recording.register",
        {
            "recording_id": recording_id,
            "title": "Buyer call",
            "started_at": "2026-10-09T13:00:00Z",
            "ended_at": "2026-10-09T14:00:00Z",
            "sha256": hashlib.sha256(b"audio").hexdigest(),
        },
    )
    assert client.put(f"/recordings/{recording_id}/audio", content=b"audio").status_code == 200
    until(lambda: len(meeting_transcriber.calls) == 1)

    rpc.call("rep.forget")  # allow-word: rep - the method's name

    assert running == []
    # The transcript, cut off, is made again from what Forget everything left.
    until(lambda: len(meeting_transcriber.calls) == 2)
    overview.release()
