"""`atlas trace list` and `atlas trace show`, spawned as an Admin runs them on the server, over runs
the engine recorded: each run and how it ended, a run still in its stage, the trigger asked for, and
each call as sent with what it answered, thought and paid for."""

import os
import subprocess
import sys
from contextlib import closing
from pathlib import Path

from atlas.store import runs
from atlas.store.db import connect
from atlas.store.sessions import create_session
from tests.fakes.fake_openai import FakeOpenAI, Reasoning, ToolCall, task_note
from tests.test_cost_report import researched
from tests.trace_command_cases import atlas, chat, woke, write_up_read
from tests.trace_command_cases import dana as dana


def test_trace_list_prints_each_run_newest_first_with_how_it_ended(
    fake_openai: FakeOpenAI, isolated_home: Path
) -> None:
    fake_openai.reply("March.")
    fake_openai.fail(400, "invalid_request_error", "The request was malformed.")
    session_id = chat(fake_openai, "When does Acme renew?", "And Globex?")
    with closing(connect()) as database:
        failed, answered = runs.recent(database)

    printed = atlas(isolated_home, "trace", "list").splitlines()

    assert len(printed) == 2
    assert failed.id in printed[0] and "failed" in printed[0] and session_id in printed[0]
    assert answered.id in printed[1] and "answered" in printed[1]
    assert "2026-10-09 15:00" in printed[1] and "chat" in printed[1]


def test_trace_list_says_so_when_there_are_no_runs(isolated_home: Path) -> None:
    assert atlas(isolated_home, "trace", "list") == "No runs yet.\n"


def test_trace_list_can_run_without_loading_the_other_reports(isolated_home: Path) -> None:
    script = (
        "import sys\n"
        "for name in ('trace_proactive', 'trace_timeline', 'trace_why', 'integrations.langfuse'):\n"
        "    sys.modules[f'atlas.{name}'] = None\n"
        "from atlas.cli import main\n"
        "main(['trace', 'list'])\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script],
        env={**os.environ, "ATLAS_HOME": str(isolated_home)},
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout == "No runs yet.\n"


def test_trace_list_says_a_run_still_in_its_stage_and_since_when(isolated_home: Path) -> None:
    still = woke("still-waiting", "waiting", "answer")
    moved = woke("moved-on", "stuck", "the sign-in failed")

    lines = atlas(isolated_home, "trace", "list").splitlines()

    [waiting] = [line for line in lines if still in line]
    assert "still waiting: answer, since 2026-10-09 15:00:09" in waiting
    assert "→" not in waiting
    [stuck] = [line for line in lines if moved in line]
    assert "waiting (answer) → stuck: the sign-in failed" in stuck


def test_trace_show_prints_each_call_as_sent_and_what_it_answered(
    fake_openai: FakeOpenAI, isolated_home: Path
) -> None:
    remember = {"action": "write", "section": "Notes", "fact": "Covers the Nordics."}
    fake_openai.reply(ToolCall("UpdateMemory", remember, call_id="call-1"))
    fake_openai.reply("Saved.")
    chat(fake_openai, "Remember that I cover the Nordics")
    with closing(connect()) as database:
        [run] = runs.recent(database)

    printed = atlas(isolated_home, "trace", "show", run.id)

    first, second = fake_openai.requests
    # The run's second call sent its first call's instructions again: printed once, then named.
    assert printed.count(first["instructions"].splitlines()[0]) == 1
    assert "instructions: as call 1" in printed
    assert "Remember that I cover the Nordics" in printed
    assert task_note(first).splitlines()[0] in printed and "developer (Task note):" in printed
    assert 'answered call UpdateMemory call-1: {"action": "write"' in printed
    assert "result call-1:" in printed and "Saved." in printed
    assert "s, worked: Entry added." in printed.split("    ran ", 1)[1].splitlines()[0]
    # The call's own tools line, not a listed skill's (video-tools: ...).
    assert "UpdateMemory" in printed.split("\n  tools: ", 1)[1].splitlines()[0]
    assert task_note(second).splitlines()[0] in printed


def test_trace_show_says_what_the_runs_paid_research_cost(isolated_home: Path) -> None:
    # Live 2026-11-07 a run's Tavily searches showed in no run's Trace.
    with closing(connect()) as database:
        create_session(database, "money-1", source="chat", model="gpt-6-luna", now=1.0)
        running = runs.begin(
            database,
            session_id="money-1",
            task_id=None,
            trigger="job",
            toolset="financial",
            surface="financial",
            prompt_version="v",
            model="gpt-6-luna",
            now=1.0,
        )
        researched(database, running, None, 1)
        researched(database, running, None, 2)

    printed = atlas(isolated_home, "trace", "show", running.id)

    assert "  paid research $0.02400: tavily web_retrieval, 2 calls, 3 units" in printed


def test_trace_show_refuses_a_run_it_does_not_have(isolated_home: Path) -> None:
    done = subprocess.run(
        [sys.executable, "-c", "from atlas.cli import main; main()", "trace", "show", "nope"],
        capture_output=True,
        text=True,
        env={**os.environ, "ATLAS_HOME": str(isolated_home)},
    )
    assert (done.returncode, done.stderr) == (1, "atlas trace show: no run nope\n")


def test_a_meetings_write_up_reading_is_its_own_side_call_listed_and_shown(
    fake_openai: FakeOpenAI, isolated_home: Path
) -> None:
    # Live 2026-11-07 the call reading a write-up into parts had no Trace anyone could list, and
    # its cost was logged as the Rolodex's.
    write_up_read(fake_openai)

    listed = atlas(isolated_home, "trace", "list", "--jobs")
    [line] = [each for each in listed.splitlines() if "side:" in each]
    assert "side call write_up" in line
    shown = atlas(isolated_home, "trace", "show", line.split()[2])
    assert "Priya takes it to the board." in shown


def test_trace_show_says_what_the_model_thought(
    fake_openai: FakeOpenAI, isolated_home: Path
) -> None:
    thought = "**Checking when Acme renews**\n\nThe contract date decides."
    fake_openai.reply(Reasoning("enc-1", summary=(thought,)), "March.")
    chat(fake_openai, "When does Acme renew?")
    with closing(connect()) as database:
        [run] = runs.recent(database)

    shown = atlas(isolated_home, "trace", "show", run.id)

    assert "  thought:" in shown and "The contract date decides." in shown


def test_trace_list_keeps_to_the_trigger_asked_for(
    fake_openai: FakeOpenAI, isolated_home: Path
) -> None:
    fake_openai.reply("March.")
    chat(fake_openai, "When does Acme renew?")

    assert atlas(isolated_home, "trace", "list", "--trigger", "event") == "No runs yet.\n"
    assert "answered" in atlas(isolated_home, "trace", "list", "--trigger", "chat")
