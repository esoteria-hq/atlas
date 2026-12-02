"""The engine's log lines: one JSON object each, carrying the run, session and profile."""

import io
import json
import logging
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime

import httpx
import pytest

from atlas import log_lines
from atlas.api.app import create_app
from atlas.store import runs
from atlas.store.db import connect
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI

pytest_plugins = ["pytester"]

NOW = datetime(2026, 10, 9, 15, 0, tzinfo=UTC)


@pytest.fixture
def written() -> Iterator[io.StringIO]:
    lines = io.StringIO()
    handler = log_lines.configure(lines, profile="rep-1")
    try:
        yield lines
    finally:
        logging.getLogger().removeHandler(handler)


def _lines(written: io.StringIO) -> list[dict[str, object]]:
    return [json.loads(line) for line in written.getvalue().splitlines()]


def test_a_line_written_outside_any_run_says_its_logger_level_and_profile(
    written: io.StringIO,
) -> None:
    logging.getLogger("atlas.example").warning("Google answered %d", 503)

    [line] = _lines(written)
    assert {key: line[key] for key in ("logger", "level", "message", "profile")} == {
        "logger": "atlas.example",
        "level": "WARNING",
        "message": "Google answered 503",
        "profile": "rep-1",
    }
    assert "run" not in line and "session" not in line


def test_a_line_written_during_a_run_carries_its_run_and_session(
    written: io.StringIO, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply("Acme renews in March.")
    with (
        rep_client(create_app(openai=fake_openai.client(), clock=lambda: NOW)) as client,
        client.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        session_id = rpc.call("session.create")["session_id"]
        rpc.submit(session_id, "When does Acme renew?")
    with closing(connect()) as database:
        [run] = runs.recent(database)

    [model_call] = [line for line in _lines(written) if line["logger"] == "atlas.store.usage"]
    assert (model_call["run"], model_call["session"]) == (run.id, session_id)


def test_an_exception_goes_with_its_line(written: io.StringIO) -> None:
    try:
        raise ValueError("no such account")
    except ValueError:
        logging.getLogger("atlas.example").exception("Reading failed")

    [line] = _lines(written)
    assert "ValueError: no such account" in str(line["exception"])


def test_a_line_written_during_a_job_says_its_job_and_job_run(written: io.StringIO) -> None:
    with closing(connect()) as database:
        token = runs.job.set(runs.InJob(database, 7, "rolodex.read"))
        try:
            logging.getLogger("atlas.example").info("read 3 people")
        finally:
            runs.job.reset(token)

    [line] = _lines(written)
    assert (line["job"], line["job_run"]) == ("rolodex.read", 7)


def test_http_clients_say_only_what_went_wrong_and_atlas_still_says_what_it_did(
    written: io.StringIO,
) -> None:
    """Every request the HTTP clients make was a line at INFO: ~800 MB of the server's log a week
    (audit 2026-11-05)."""
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200))) as client:
        client.get("https://api.deepseek.com/models")
    for name in ("httpx", "httpx2", "httpcore", "httpcore2"):
        logging.getLogger(name).info("HTTP Request: GET https://example.com 200 OK")
        logging.getLogger(name).warning("%s couldn't reach example.com", name)
    logging.getLogger("atlas.tools.tool_search").info("tool_search found 3 tools")

    assert [(line["logger"], line["message"]) for line in _lines(written)] == [
        ("httpx", "httpx couldn't reach example.com"),
        ("httpx2", "httpx2 couldn't reach example.com"),
        ("httpcore", "httpcore couldn't reach example.com"),
        ("httpcore2", "httpcore2 couldn't reach example.com"),
        ("atlas.tools.tool_search", "tool_search found 3 tools"),
    ]


EARLIER_AND_LATER_TESTS = """
import io
import logging

import httpx

from atlas import log_lines


def test_an_earlier_test_writes_the_engines_lines():
    handler = log_lines.configure(io.StringIO(), profile="user-1")
    logging.getLogger().removeHandler(handler)


def test_a_later_test_reads_the_request_line_httpx_logs(caplog):
    caplog.set_level(logging.INFO)
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200))) as client:
        client.get("https://api.zerobounce.net/v2/getcredits")
    assert "https://api.zerobounce.net/v2/getcredits" in caplog.text
"""


UVICORN_THEN_THE_ROOT = """
import io
import logging

import uvicorn


def test_an_earlier_test_sets_up_uvicorn_as_an_engine_start_does():
    uvicorn.Config(app=lambda scope, receive, send: None)


def test_a_later_test_hears_uvicorns_errors_at_the_root():
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    logging.getLogger().addHandler(handler)
    try:
        logging.getLogger("uvicorn.error").error("returned without completing handshake")
    finally:
        logging.getLogger().removeHandler(handler)
    assert "without completing handshake" in stream.getvalue()
"""


def test_a_later_test_in_the_same_process_hears_uvicorns_lines_after_one_set_uvicorn_up(
    pytester: pytest.Pytester,
) -> None:
    """`uvicorn.Config` stops uvicorn's lines reaching the root for the whole process; the tests
    after it in a process must still hear them (CI run 44954545794: the socket goodbyes test heard
    no `uvicorn.error` once a file before it in its process had set uvicorn up)."""
    pytester.makepyfile(test_in_order=UVICORN_THEN_THE_ROOT)

    result = pytester.runpytest_inprocess("-p", "tests.conftest", "-p", "no:cacheprovider")

    assert result.parseoutcomes() == {"passed": 2}, "\n".join(result.outlines)


UVICORN_FOR_A_MODULE_THEN_THE_ROOT = """
import io
import logging

import pytest
import uvicorn


@pytest.fixture(scope="module")
def servers():
    uvicorn.Config(app=lambda scope, receive, send: None)


def test_a_test_beside_servers_started_for_its_module(servers):
    pass
"""

THE_ROOT_IN_THE_NEXT_FILE = """
import io
import logging


def test_a_test_in_the_next_file_hears_uvicorns_errors_at_the_root():
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    logging.getLogger().addHandler(handler)
    try:
        logging.getLogger("uvicorn.error").error("returned without completing handshake")
    finally:
        logging.getLogger().removeHandler(handler)
    assert "without completing handshake" in stream.getvalue()
"""


def test_a_file_after_one_that_set_uvicorn_up_for_its_module_hears_uvicorns_lines(
    pytester: pytest.Pytester,
) -> None:
    """A module-scoped fixture sets uvicorn up before any of its module's tests begin, so the
    loggers as each test began already had uvicorn's lines stopped short of the root, and every
    file after it in the process heard no `uvicorn.error` (CI run 44956026713: the gateway's
    servers, then this file's uvicorn test)."""
    pytester.makepyfile(
        test_1_servers=UVICORN_FOR_A_MODULE_THEN_THE_ROOT,
        test_2_root=THE_ROOT_IN_THE_NEXT_FILE,
    )

    result = pytester.runpytest_inprocess("-p", "tests.conftest", "-p", "no:cacheprovider")

    assert result.parseoutcomes() == {"passed": 2}, "\n".join(result.outlines)


def test_a_later_test_in_the_same_process_still_reads_httpxs_request_lines(
    pytester: pytest.Pytester,
) -> None:
    """`configure` quiets the HTTP clients for the whole process; a test worker running the suite's
    tests one after another must not carry that into the next test (CI's shard 3, 2026-11-08: the
    ZeroBounce key test missed its getcredits line after the socket goodbyes test)."""
    pytester.makepyfile(test_in_order=EARLIER_AND_LATER_TESTS)

    result = pytester.runpytest_inprocess("-p", "tests.conftest", "-p", "no:cacheprovider")

    assert result.parseoutcomes() == {"passed": 2}, "\n".join(result.outlines)
