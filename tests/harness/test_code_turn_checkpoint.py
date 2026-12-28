"""The snapshot before a local Atlas Code turn: git runs beside the engine, and the turn waits."""

from __future__ import annotations

import asyncio
import json
import threading
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest

from atlas.harness.agent import Agent
from atlas.harness.events import MessageComplete
from atlas.store import code_checkpoints
from atlas.store.db import connect
from atlas.tools import code_checkpoints as git_snapshots
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.harness.external_harness_helpers import (
    init_git_repo,
    model_config,
    patch_binary,
    setup_session,
    write_mock_cli,
)
from tests.waits import HANG_GUARD

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 12, 18, 10, 30, tzinfo=UTC)
EDITED = "edited by the turn\n"


class HeldSnapshot:
    """Holds the real snapshot until the engine's event loop has run something else."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.started = asyncio.Event()
        self.go_on = threading.Event()
        self.loop_ran = False
        self._loop = asyncio.get_running_loop()
        self._real = git_snapshots.snapshot_workspace
        monkeypatch.setattr(git_snapshots, "snapshot_workspace", self._snapshot)

    def _snapshot(self, workspace: str | Path) -> str | None:
        self._loop.call_soon_threadsafe(self.started.set)
        self.loop_ran = self.go_on.wait(HANG_GUARD)
        return self._real(workspace)


def _claude_that_edits(folder: Path, target: Path, launched: Path) -> Path:
    done = {"type": "result", "subtype": "success", "result": "Done.", "session_id": "s"}
    lines = (
        f"open({str(launched)!r}, 'w')",
        f"open({str(target)!r}, 'w').write({EDITED!r})",
        f"print({json.dumps(done)!r}, flush=True)",
    )
    return write_mock_cli(folder / "mock-claude", "\n".join(lines))


@pytest.mark.parametrize("harness", ["atlas", "claude_code"])
@pytest.mark.parametrize("stopped", [False, True])
async def test_the_engine_keeps_working_while_the_turn_waits_for_its_checkpoint(
    harness: str,
    stopped: bool,
    fake_openai: FakeOpenAI,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = tmp_path / "repo"
    init_git_repo(repo)
    target = repo / "app.py"
    before = target.read_text(encoding="utf-8")
    launched = tmp_path / "launched"
    patch_binary(monkeypatch, "claude", _claude_that_edits(tmp_path, target, launched))
    if harness == "atlas":
        fake_openai.reply(ToolCall("CodeWrite", {"path": "app.py", "content": EDITED}))
        fake_openai.reply("Done.")

    with closing(connect()) as connection:
        setup_session(connection, "s", repo, harness=harness, approval_mode="auto")
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=model_config(),
            profile="test",
            clock=lambda: NOW,
        )
        held = HeldSnapshot(monkeypatch)
        run = agent.run("s", "Edit app.py", trigger="chat", toolset="code", surface="code")

        async def collect() -> list[object]:
            return [event async for event in run.events]

        turn = asyncio.create_task(collect())
        await asyncio.wait_for(held.started.wait(), HANG_GUARD)
        await asyncio.sleep(0.2)
        assert target.read_text(encoding="utf-8") == before
        assert not fake_openai.requests
        if stopped:
            run.control.stop()
        held.go_on.set()
        events = await asyncio.wait_for(turn, HANG_GUARD)
        await agent.aclose()

        assert held.loop_ran
        final = events[-1]
        assert isinstance(final, MessageComplete)
        assert final.status == ("interrupted" if stopped else "complete")
        assert launched.exists() is (harness == "claude_code" and not stopped)
        assert (target.read_text(encoding="utf-8") == EDITED) is not stopped
        [checkpoint] = code_checkpoints.list_for_session(connection, "s")
        assert checkpoint.label == "Edit app.py"
        git_snapshots.restore_workspace(repo, checkpoint.tree_sha)
        assert target.read_text(encoding="utf-8") == before
