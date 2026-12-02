"""Prompt cache keys over /ws (.scratch/context-and-cache/spec.md, Cache key and prefix
stability): a session's run calls share `<profile>:<session id>`, a side call carries
`<profile>:<kind>`, so one user's many tasks don't crowd one cache route."""

import time
from collections.abc import Callable

from atlas import config
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.side_calls import is_title_call
from tests.waits import HANG_GUARD


def _until(happened: Callable[[], bool], what: str) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while not happened():
        if time.monotonic() > deadline:
            raise AssertionError(f"{what} did not happen in {HANG_GUARD:.0f}s")
        time.sleep(0.01)


def test_a_sessions_run_calls_share_its_key_and_a_title_has_its_own(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    profile = config.profile_name()
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply(ToolCall("SearchPastChats", {"query": "Acme"}))
    fake_openai.reply("Nothing earlier on Acme.")
    for number in range(2, 4):
        fake_openai.reply(f"Noted {number}.")

    rpc.submit(session, "Anything on Acme?")
    for number in range(2, 4):
        rpc.submit(session, f"Message {number}")
    _until(lambda: any(is_title_call(body) for body in fake_openai.side_requests), "the title")

    assert {body["prompt_cache_key"] for body in fake_openai.requests} == {f"{profile}:{session}"}
    titles = [body for body in fake_openai.side_requests if is_title_call(body)]
    assert titles
    assert {body["prompt_cache_key"] for body in titles} == {f"{profile}:title"}
