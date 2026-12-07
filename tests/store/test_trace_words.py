"""A model call's answer is found by the words in its text, its reasoning and the tools it called,
never by a tool call's id."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing

import pytest

from atlas.store import run_search, traces
from atlas.store.db import connect
from atlas.store.usage import Usage


@pytest.fixture
def answered() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as database:
        begun = traces.begin(database, {"input": []}, model="gpt-6-luna", now=1.0)
        traces.ended(
            begun,
            status="answered",
            output=traces.Output(
                text="Looking now.",
                tool_calls=[("call-orchid", "SearchEmailThreads", '{"words": "Acme invoice"}')],
                reasoning=["The user means the renewal."],
            ),
            usage=Usage(),
            first_token_at=None,
            now=2.0,
        )
        yield database


@pytest.mark.parametrize(
    ("words", "found"),
    [
        ("Looking now", True),
        ("renewal", True),
        ("SearchEmailThreads", True),
        ("Acme invoice", True),
        ("call-orchid", False),
        ("nowhere said", False),
    ],
)
def test_a_side_calls_answer_holds_its_text_reasoning_and_tool_calls_but_no_call_id(
    answered: sqlite3.Connection, words: str, found: bool
) -> None:
    assert bool(run_search.side_calls_holding(answered, words)) is found
