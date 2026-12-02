"""`atlas trace list`'s search, spawned as an Admin runs it: `--grep` over the values a run's Trace
holds and what the user wrote while it went, job runs and side calls with `--jobs`, a window's
written UTC offset, `--limit`, and every user's profile with `--all`."""

import json
import sqlite3
from collections.abc import Generator, Sequence
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path

import pytest

from atlas.store import jobs, runs, traces
from atlas.store.db import connect
from atlas.store.sessions import Message, add_message, create_session
from atlas.store.usage import Usage
from tests.trace_command_cases import atlas, refused


def _at(hour: int, minute: int = 0) -> float:
    return datetime(2026, 11, 10, hour, minute, tzinfo=UTC).timestamp()


@contextmanager
def _running(
    database: sqlite3.Connection, session_id: str, at: float, *, ends: float | None
) -> Generator[runs.Running]:
    """A chat run of the session from `at`, ended at `ends` (None: still going)."""
    _chat(database, session_id, at)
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
    token = runs.current.set(running)
    try:
        yield running
    finally:
        runs.current.reset(token)
    if ends is not None:
        runs.end(database, running.id, ending="answered", detail=None, usage=Usage(), now=ends)


def _chat(database: sqlite3.Connection, session_id: str, at: float) -> None:
    if database.execute("SELECT 1 FROM sessions WHERE id = ?", (session_id,)).fetchone() is None:
        create_session(database, session_id, source="chat", model="gpt-6-luna", now=at)


def _answered(database: sqlite3.Connection | None, output: traces.Output, at: float) -> None:
    """A model call at `at` that answered `output`: the run's, the job run's, or a side call."""
    begun = traces.begin(database, {"model": "gpt-6-luna"}, model="gpt-6-luna", now=at)
    traces.ended(
        begun, status="answered", output=output, usage=Usage(), first_token_at=None, now=at + 1
    )


def _tool(database: sqlite3.Connection, name: str, arguments: str, output: str, at: float) -> None:
    traces.tool_called(
        database,
        call_id=f"call-{at}",
        name=name,
        arguments=arguments,
        output=output,
        ok=True,
        summary="",
        started_at=at,
        now=at + 1,
    )


def _said(database: sqlite3.Connection, session_id: str, words: str, at: float) -> None:
    _chat(database, session_id, at)
    add_message(database, session_id, Message("user", words), now=at)


def _listed(printed: str) -> list[str]:
    """The sessions of the runs listed, in order."""
    return [
        line.split("session ")[1].split()[0] for line in printed.splitlines() if "session " in line
    ]


def _grep(home: Path, words: str, *more: str) -> str:
    return atlas(home, "trace", "list", "--grep", words, *more)


def test_grep_finds_what_the_model_said_and_called_never_the_keys_it_is_stored_under(
    isolated_home: Path,
) -> None:
    with closing(connect()) as database:
        with _running(database, "contract", _at(14), ends=_at(14, 5)):
            _answered(
                database,
                traces.Output(
                    text="Acme renews in March.",
                    tool_calls=[("call-1", "LookUpAccount", '{"account": "Acme"}')],
                    reasoning_items=1,
                    reasoning=["Checking the contract date."],
                ),
                _at(14, 1),
            )
        with _running(database, "plain", _at(15), ends=_at(15, 5)):
            _answered(database, traces.Output(text="Hello."), _at(15, 1))

    # Every stored output is JSON with these keys; none is a value either run holds.
    for key in ("reasoning", "text", "false", "_", "tool_calls"):
        assert _grep(isolated_home, key) == "No runs found.\n", key
    assert _listed(_grep(isolated_home, "contract date")) == ["contract"]
    assert _listed(_grep(isolated_home, "lookupaccount")) == ["contract"]
    assert _listed(_grep(isolated_home, '"account": "ACME"')) == ["contract"]
    assert _listed(_grep(isolated_home, "hello")) == ["plain"]


def test_grep_finds_what_the_user_sent_while_the_run_went(isolated_home: Path) -> None:
    with closing(connect()) as database:
        _said(database, "told", "Email Acme about the renewal", _at(13, 59))
        with _running(database, "told", _at(14), ends=_at(14, 5)):
            _said(database, "told", "No, stop: I said Globex", _at(14, 2))
        _said(database, "told", "Thanks, Initech next", _at(14, 10))
        with _running(database, "going", _at(16), ends=None):
            _said(database, "going", "Stop emailing Hooli", _at(16, 1))

    assert _listed(_grep(isolated_home, "i said globex")) == ["told"]
    window = ("--since", "2026-11-10T13:00", "--until", "2026-11-10T15:00")
    assert _listed(_grep(isolated_home, "globex", *window)) == ["told"]
    assert _grep(isolated_home, "globex", "--since", "2026-11-10T15:00") == "No runs found.\n"
    # Written after the run had ended, before any run of the session: no run's.
    assert _grep(isolated_home, "initech") == "No runs found.\n"
    assert _listed(_grep(isolated_home, "emailing hooli")) == ["going"]


def test_grep_finds_accented_words_quotes_and_backslashes_however_they_were_stored(
    isolated_home: Path,
) -> None:
    with closing(connect()) as database:
        with _running(database, "raw", _at(14), ends=_at(14, 5)):
            # Arguments as the model wrote them: raw UTF-8, a quote escaped.
            arguments = json.dumps({"to": 'Ñandú "Le Bon"', "path": "C:\\Temp"}, ensure_ascii=False)
            _tool(database, "SendEmail", arguments, "Sent.", _at(14, 1))
        with _running(database, "escaped", _at(15), ends=_at(15, 5)):
            # A result stored as JSON with its letters escaped, and the model's own answer.
            result = json.dumps({"said": "Zoë's offer: 50% off_now"})
            _tool(database, "ReadMail", "{}", result, _at(15, 1))
            _answered(database, traces.Output(text='Müller said "no"'), _at(15, 2))
        with _running(database, "near", _at(16), ends=_at(16, 5)):
            # Each nearly what is searched for below: only a letter, a quote or a % apart.
            near = 'C:Temp holds 50 percent offxnow for Nandu "Le Bon", Zoe\'s, Muller "no"'
            _answered(database, traces.Output(text=near), _at(16, 1))

    assert _listed(_grep(isolated_home, 'Ñandú "Le')) == ["raw"]
    assert _listed(_grep(isolated_home, 'ñANDÚ "le bon"')) == ["raw"]
    assert _listed(_grep(isolated_home, "C:\\Temp")) == ["raw"]
    assert _listed(_grep(isolated_home, "ZOË'S")) == ["escaped"]
    assert _listed(_grep(isolated_home, "50% off_now")) == ["escaped"]
    assert _listed(_grep(isolated_home, 'MÜLLER said "No"')) == ["escaped"]
    # % and _ are only themselves, never any text or any letter.
    assert _grep(isolated_home, "50%offxnow") == "No runs found.\n"
    assert _grep(isolated_home, "off_now", "--since", "2026-11-10T16:00") == "No runs found.\n"


def _job_run(database: sqlite3.Connection, job_id: str, at: float, output: traces.Output) -> None:
    jobs.add_job(database, job_id, job_id, every_seconds=3600, next_run_at=at)
    claim = jobs.claim_due_job(database, now=at, leases={job_id: 60})
    assert claim is not None
    token = runs.job.set(runs.InJob(database, claim.run_id, claim.job_id))
    try:
        _answered(database, output, at)
    finally:
        runs.job.reset(token)


def test_jobs_with_grep_lists_the_job_runs_and_side_calls_that_hold_the_words(
    isolated_home: Path,
) -> None:
    with closing(connect()) as database:
        _job_run(database, "reading", _at(14), traces.Output(text="Read the Globex mail."))
        _job_run(database, "tidying", _at(14, 30), traces.Output(text="Nothing to tidy."))
        _answered(database, traces.Output(text="Priya takes Globex to the board."), _at(15))
        _answered(database, traces.Output(text="No decisions."), _at(15, 30))

    printed = atlas(isolated_home, "trace", "list", "--jobs", "--grep", "globex")

    lines = printed.splitlines()
    assert len(lines) == 2
    assert "side call" in lines[0] and "job reading" in lines[1]
    assert atlas(isolated_home, "trace", "list", "--jobs", "--grep", "reasoning") == (
        "No runs found.\n"
    )
    windowed = ("--jobs", "--grep", "globex", "--since", "2026-11-10T14:45")
    assert "side call" in atlas(isolated_home, "trace", "list", *windowed)
    assert "job reading" not in atlas(isolated_home, "trace", "list", *windowed)


def test_jobs_since_without_until_leaves_out_job_runs_and_side_calls_before_it(
    isolated_home: Path,
) -> None:
    with closing(connect()) as database:
        _job_run(database, "reading", _at(14), traces.Output(text="Read."))
        _answered(database, traces.Output(text="Parts."), _at(14, 30))

    early = atlas(isolated_home, "trace", "list", "--jobs", "--since", "2026-11-10T13:00")
    late = atlas(isolated_home, "trace", "list", "--jobs", "--since", "2026-11-10T15:00")

    assert "job reading" in early and "side call" in early
    assert late == "No runs yet.\n"


def test_jobs_refuses_session_and_failed_which_find_runs_alone(isolated_home: Path) -> None:
    for asked in (("--session", "c0ffee11-aaaa"), ("--failed",)):
        assert refused(isolated_home, "trace", "list", "--jobs", *asked) == (
            2,
            "atlas trace: --session and --failed find runs, not job runs or side calls;"
            " leave out --jobs\n",
        )


@pytest.fixture
def profiles(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, isolated_home: Path) -> Path:
    """The server's profiles: dana's chat runs at 13:00, 14:30, 15:30 and 16:30 on 2026-11-10 and
    erin's at 14:45 and 17:00, each in a session named for its time; returns their root."""
    root = tmp_path / "profiles"
    for name, times in (
        ("dana", ((13, 0), (14, 30), (15, 30), (16, 30))),
        ("erin", ((14, 45), (17, 0))),
    ):
        monkeypatch.setenv("ATLAS_HOME", str(root / name / ".atlas"))
        with closing(connect()) as database:
            for hour, minute in times:
                with _running(database, f"at-{hour}{minute:02}", _at(hour, minute), ends=None):
                    pass
    monkeypatch.setenv("ATLAS_HOME", str(isolated_home))
    return root


def _of(root: Path, *who: str) -> Sequence[str]:
    return (*who, "--profiles-root", str(root))


def test_since_and_until_honour_a_written_utc_offset(profiles: Path, isolated_home: Path) -> None:
    dana = _of(profiles, "--rep", "dana")  # allow-word: rep - the option's name
    offset = ("--since", "2026-11-10T16:00+02:00", "--until", "2026-11-10T17:00+02:00")
    zulu = ("--since", "2026-11-10T14:00Z", "--until", "2026-11-10T15:00Z")

    assert _listed(atlas(isolated_home, "trace", "list", *dana, *offset)) == ["at-1430"]
    assert _listed(atlas(isolated_home, "trace", "list", *dana, *zulu)) == ["at-1430"]
    timeline = atlas(isolated_home, "trace", "timeline", *dana, *offset)
    assert [line.split()[-1] for line in timeline.splitlines()] == ["at-1430"]


def test_all_with_a_window_lists_every_users_runs_in_it_oldest_first(
    profiles: Path, isolated_home: Path
) -> None:
    window = ("--since", "2026-11-10T14:00", "--until", "2026-11-10T16:00")

    printed = atlas(isolated_home, "trace", "list", *_of(profiles, "--all"), *window)

    assert [
        (line.split()[0], line.split("session ")[1].split()[0]) for line in printed.splitlines()
    ] == [
        ("dana", "at-1430"),
        ("erin", "at-1445"),
        ("dana", "at-1530"),
    ]


def test_list_refuses_a_limit_below_one(isolated_home: Path) -> None:
    for limit in ("0", "-3"):
        status, said = refused(isolated_home, "trace", "list", "--limit", limit)
        assert status == 2
        assert said.splitlines()[-1] == (
            f"atlas trace list: error: argument --limit: give 1 or more, not {limit}"
        )
