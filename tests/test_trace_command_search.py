"""`atlas trace list` narrowed to one chat (`--session`) or to the runs holding some words
(`--grep`): a short, ambiguous or unknown id, words in a message, an answer or a tool call, kept to
the window and session asked for."""

from contextlib import closing
from pathlib import Path

from atlas.store.db import connect
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.trace_command_cases import at_hour, atlas, chat, ran_at, refused, sessions_listed
from tests.trace_command_cases import dana as dana


def test_trace_list_session_prints_that_sessions_runs_oldest_first(isolated_home: Path) -> None:
    with closing(connect()) as database:
        later = ran_at(database, "5e55a01d-bbbb", at_hour(15))
        ran_at(database, "c0ffee11-aaaa", at_hour(14))
        first = ran_at(database, "5e55a01d-bbbb", at_hour(13))

    printed = atlas(isolated_home, "trace", "list", "--session", "5e55a01d")

    lines = printed.splitlines()
    assert len(lines) == 2
    assert first in lines[0] and later in lines[1]


def test_trace_list_session_says_when_the_id_is_short_ambiguous_or_unknown(
    isolated_home: Path,
) -> None:
    with closing(connect()) as database:
        ran_at(database, "c0ffee11-aaaa", at_hour(13))
        ran_at(database, "c0ffee11-bbbb", at_hour(14))

    assert refused(isolated_home, "trace", "list", "--session", "c0ffee11") == (
        1,
        "atlas trace: session c0ffee11 is ambiguous: c0ffee11-aaaa, c0ffee11-bbbb\n",
    )
    assert refused(isolated_home, "trace", "list", "--session", "deadbeef") == (
        1,
        "atlas trace: no session deadbeef\n",
    )
    assert refused(isolated_home, "trace", "list", "--session", "c0ffee") == (
        2,
        "atlas trace: give at least 8 characters of the session's id\n",
    )
    assert sessions_listed(atlas(isolated_home, "trace", "list", "--session", "c0ffee11-bbbb")) == [
        "c0ffee11-bbbb"
    ]


def test_trace_list_grep_finds_the_run_whose_message_or_answer_held_the_words(
    fake_openai: FakeOpenAI, isolated_home: Path
) -> None:
    fake_openai.reply("Renews in March.")
    acme = chat(fake_openai, "When does Acme renew?")
    fake_openai.reply("Dinner is at Café Müller.")
    globex = chat(fake_openai, "Book the Globex dinner")

    assert sessions_listed(atlas(isolated_home, "trace", "list", "--grep", "ACME")) == [acme]
    assert sessions_listed(atlas(isolated_home, "trace", "list", "--grep", "renews in march")) == [
        acme
    ]
    assert sessions_listed(atlas(isolated_home, "trace", "list", "--grep", "café müller")) == [
        globex
    ]
    assert atlas(isolated_home, "trace", "list", "--grep", "initech") == "No runs found.\n"


def test_trace_list_grep_finds_words_in_a_tool_calls_arguments_and_result(
    fake_openai: FakeOpenAI, isolated_home: Path
) -> None:
    remember = {"action": "write", "section": "Notes", "fact": "Covers the Baltics."}
    fake_openai.reply(ToolCall("UpdateMemory", remember, call_id="call-1"))
    fake_openai.reply("Saved.")
    remembered = chat(fake_openai, "Remember my patch")
    fake_openai.reply("March.")
    chat(fake_openai, "When does Acme renew?")

    assert sessions_listed(atlas(isolated_home, "trace", "list", "--grep", "baltics")) == [
        remembered
    ]
    assert sessions_listed(atlas(isolated_home, "trace", "list", "--grep", "entry added")) == [
        remembered
    ]


def test_trace_list_grep_keeps_to_the_window_and_session(
    fake_openai: FakeOpenAI, isolated_home: Path
) -> None:
    fake_openai.reply("March.")
    acme = chat(fake_openai, "When does Acme renew?")
    fake_openai.reply("March too.")
    other = chat(fake_openai, "And Acme's parent?")

    before = ("--until", "2026-10-09T14:00")
    around = ("--since", "2026-10-09T14:00", "--until", "2026-10-09T16:00")
    assert atlas(isolated_home, "trace", "list", "--grep", "acme", *before) == "No runs found.\n"
    assert sorted(
        sessions_listed(atlas(isolated_home, "trace", "list", "--grep", "acme", *around))
    ) == sorted([acme, other])
    assert sessions_listed(
        atlas(isolated_home, "trace", "list", "--grep", "acme", "--session", other)
    ) == [other]
