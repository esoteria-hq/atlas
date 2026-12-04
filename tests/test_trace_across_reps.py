"""`atlas trace` across the server's profiles, as an Admin runs it: every rep's runs read in place
and never changed, one rep's, failures alone, a timeline of an evening, and an export."""

import json
import os
import shutil
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest

from atlas import paths
from atlas.store import approvals, runs
from atlas.store.db import connect
from atlas.store.sessions import create_session
from atlas.store.usage import Usage
from tests.trace_command_cases import atlas

# 2026-10-09 15:00 UTC, and an hour after.
AT = 1_791_558_000.0
LATER = AT + 3_600


def _profile(root: Path, name: str, monkeypatch: pytest.MonkeyPatch) -> sqlite3.Connection:
    """A profile's database at `root/<name>/.atlas/atlas.db`, as the server lays them out."""
    monkeypatch.setenv("ATLAS_HOME", str(root / name / ".atlas"))
    return connect()


def _ran(database: sqlite3.Connection, session_id: str, at: float, ending: runs.Ending) -> str:
    create_session(database, session_id, source="chat", model="gpt-6-luna", now=at)
    run = runs.begin(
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
    detail = "OpenAI error 500: busy" if ending == "failed" else None
    runs.end(database, run.id, ending=ending, detail=detail, usage=Usage(cost_usd=0.01), now=at + 9)
    return run.id


@pytest.fixture
def fleet(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    isolated_home: Path,
    migrated_database: Path,
) -> Path:
    root = tmp_path / "profiles"
    for name in ("dana", "sam"):
        database = paths.database(root / name / ".atlas")
        database.parent.mkdir(parents=True)
        shutil.copyfile(migrated_database, database)
    with closing(_profile(root, "dana", monkeypatch)) as dana:
        _ran(dana, "dana-chat", AT, "answered")
        _ran(dana, "dana-later", LATER, "failed")
    with closing(_profile(root, "sam", monkeypatch)) as sam:
        _ran(sam, "sam-chat", AT + 60, "answered")
    monkeypatch.setenv("ATLAS_HOME", str(isolated_home))
    return root


def test_list_all_reads_every_reps_runs_newest_first_naming_the_rep(
    fleet: Path, isolated_home: Path
) -> None:
    before = {path: path.stat().st_mtime for path in fleet.glob("*/.atlas/atlas.db")}

    printed = atlas(isolated_home, "trace", "list", "--all", "--profiles-root", str(fleet))

    lines = printed.splitlines()
    assert [line.split()[0] for line in lines] == ["dana", "sam", "dana"]
    assert "dana-later" in lines[0] and "sam-chat" in lines[1] and "dana-chat" in lines[2]
    assert {path: path.stat().st_mtime for path in before} == before


def test_list_one_reps_failures(fleet: Path, isolated_home: Path) -> None:
    printed = atlas(
        isolated_home, "trace", "list", "--rep", "dana", "--failed", "--profiles-root", str(fleet)
    )

    [line] = printed.splitlines()
    assert "dana-later" in line and "failed (OpenAI error 500: busy)" in line


def test_list_since_keeps_to_the_runs_from_then(fleet: Path, isolated_home: Path) -> None:
    printed = atlas(
        isolated_home,
        "trace",
        "list",
        "--all",
        "--since",
        "2026-10-09T15:30",
        "--profiles-root",
        str(fleet),
    )

    [line] = printed.splitlines()
    assert "dana-later" in line


def test_timeline_puts_a_reps_runs_and_cards_in_time_order(
    fleet: Path, isolated_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with closing(_profile(fleet, "dana", monkeypatch)) as dana:
        approvals.create_card(
            dana,
            session_id="dana-chat",
            tool_call_id="call-1",
            connection_id=None,
            account="dana@acme.com",
            kind="email.send",
            payload={"to": ["priya@acme.com"], "subject": "Contract", "body": "Attached."},
            summary="Email to priya@acme.com: Contract",
            now=AT + 5,
        )
    monkeypatch.setenv("ATLAS_HOME", str(isolated_home))

    printed = atlas(
        isolated_home,
        "trace",
        "timeline",
        "--rep",
        "dana",
        "--since",
        "2026-10-09",
        "--profiles-root",
        str(fleet),
    )

    said = [line.split("  ", 1)[1] for line in printed.splitlines()]
    assert [line.split()[0] for line in said] == ["run", "card", "ended", "run", "ended"]
    assert "Email to priya@acme.com: Contract" in said[1]


def test_export_writes_a_run_with_its_calls_as_json(fleet: Path, isolated_home: Path) -> None:
    listed = atlas(isolated_home, "trace", "list", "--rep", "sam", "--profiles-root", str(fleet))
    run_id = listed.split()[3]

    exported = json.loads(
        atlas(
            isolated_home, "trace", "export", run_id, "--rep", "sam", "--profiles-root", str(fleet)
        )
    )

    assert (exported["run"]["id"], exported["run"]["session_id"]) == (run_id, "sam-chat")
    assert (exported["calls"], exported["tool_calls"]) == ([], [])


def test_a_rep_with_no_profile_is_refused(fleet: Path, isolated_home: Path) -> None:
    done = subprocess.run(
        [sys.executable, "-c", "from atlas.cli import main; main()", "trace", "list"]
        + ["--rep", "nobody", "--profiles-root", str(fleet)],
        capture_output=True,
        text=True,
        env={**os.environ, "ATLAS_HOME": str(isolated_home)},
    )
    assert (done.returncode, done.stderr) == (1, "atlas trace: no profile nobody\n")
