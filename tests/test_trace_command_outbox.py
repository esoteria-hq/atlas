"""What `atlas trace` says of the Traces waiting for Langfuse and does with them: how much they
hold, what Langfuse refused and sending it again, giving up on a refused one, and no save without a
Langfuse."""

import os
import subprocess
import sys
from contextlib import closing
from pathlib import Path

from atlas.store import trace_outbox
from atlas.store.db import connect
from tests.fakes.fake_openai import FakeOpenAI
from tests.trace_command_cases import ANSWER, atlas, chat, refused_copy
from tests.trace_command_cases import dana as dana


def test_trace_size_says_how_much_the_traces_hold(
    fake_openai: FakeOpenAI, isolated_home: Path
) -> None:
    assert atlas(isolated_home, "trace", "size") == (
        "Traces: 0 runs, 0 calls (model, picture and speech), 0 tool calls, 0.0 MB; 0 waiting"
        " for Langfuse\n"
    )
    fake_openai.reply(ANSWER)
    chat(fake_openai, "When does Acme renew?")

    held = atlas(isolated_home, "trace", "size")

    assert held.startswith("Traces: 1 runs, 2 calls (model, picture and speech), 1 tool calls, ")
    assert ", 0.0 MB;" not in held
    assert held.endswith("; 1 waiting for Langfuse, the oldest since 2026-10-09 15:00:00\n")


def test_trace_size_says_what_langfuse_refused_and_retry_sends_it_again(
    fake_openai: FakeOpenAI, isolated_home: Path
) -> None:
    refused_copy(fake_openai)

    held = atlas(isolated_home, "trace", "size")

    assert held.endswith(
        "; 0 waiting for Langfuse; 1 refused by Langfuse, the oldest since 2026-10-09 15:00:00"
        " (atlas trace outbox list, retry or discard)\n"
    )
    listed = atlas(isolated_home, "trace", "outbox", "list")
    assert "Langfuse answered 400: bad" in listed and "run" in listed
    assert atlas(isolated_home, "trace", "outbox", "retry") == (
        "1 refused item(s) go again at the next copy.\n"
    )
    assert "; 1 waiting for Langfuse" in atlas(isolated_home, "trace", "size")


def test_trace_outbox_discard_gives_up_on_a_refused_item(
    fake_openai: FakeOpenAI, isolated_home: Path
) -> None:
    refused_copy(fake_openai)
    with closing(connect()) as database:
        [refused] = trace_outbox.refused(database)

    assert atlas(isolated_home, "trace", "outbox", "discard", "--id", str(refused.id)) == (
        "1 refused item(s) discarded.\n"
    )
    assert atlas(isolated_home, "trace", "size").endswith("; 0 waiting for Langfuse\n")


def test_trace_save_refuses_without_a_langfuse(
    fake_openai: FakeOpenAI, isolated_home: Path
) -> None:
    done = subprocess.run(
        [sys.executable, "-c", "from atlas.cli import main; main()", "trace", "save", "r1"]
        + ["--set", "renewals"],
        capture_output=True,
        text=True,
        env={**os.environ, "ATLAS_HOME": str(isolated_home)},
    )
    assert (done.returncode, done.stderr) == (
        1,
        "atlas trace save: no Langfuse is configured for the profile\n",
    )
