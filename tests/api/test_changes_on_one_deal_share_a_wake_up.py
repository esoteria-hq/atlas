"""Changes on one deal that arrive before its Wake-up starts share that Wake-up
(docs/adr/2026-11-15-one-run-per-open-item.md): a change on the thread, or on a source of the Open
item, of a Wake-up still waiting to start joins it instead of starting a run of its own, and that
Wake-up's Task note says every change that came with it. Before, three emails on one thread ran
three Wake-ups one after another, the later ones finding nothing new."""

import json
from contextlib import closing
from typing import Any

from fastapi.testclient import TestClient

from atlas.store.db import connect
from tests.api import test_one_run_per_open_item as one_run
from tests.api.rpc import Rpc
from tests.api.test_one_run_per_open_item import (
    DANA,
    SIGNED,
    about,
    an_item_citing,
    arrives,
    connected,
    requests_of,
)
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, Hold
from tests.waits import quiet_for, until

clock = one_run.clock
app_options = one_run.app_options

type Body = dict[str, Any]

KICKOFF = "Kickoff for the pilot"


def wake_ups(*threads: str) -> list[str]:
    """The task each email on `threads` belongs to, oldest email first."""
    marks = ",".join("?" * len(threads))
    with closing(connect()) as database:
        return [
            str(row[0])
            for row in database.execute(
                "SELECT o.task_id FROM proactive_observations o "
                f"WHERE json_extract(o.context_json,'$.message.thread_id') IN ({marks}) "
                "AND o.task_id IS NOT NULL ORDER BY o.received_at,o.rowid",
                threads,
            )
        ]


def test_emails_on_one_thread_behind_a_running_wake_up_share_the_next_one(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    account = connected(rpc, browser, fake_google, fake_openai)
    first = Hold()
    fake_openai.reply(first, "Dana's email is read.", when=about(DANA))
    fake_openai.reply("The signed form and the kickoff are read.", when=about(SIGNED))
    arrives(fake_google, clock, account, "dana-thread", DANA)
    first.wait_reached()
    try:
        arrives(fake_google, clock, account, "dana-thread", SIGNED)
        until(lambda: len(wake_ups("dana-thread")) == 2)
        arrives(fake_google, clock, account, "dana-thread", KICKOFF)
        tasks = until(lambda: len(found := wake_ups("dana-thread")) == 3 and found)
        assert tasks[1] == tasks[2] != tasks[0], tasks
        assert quiet_for(1, lambda: requests_of(fake_openai, SIGNED))
    finally:
        first.release()

    [shared] = until(lambda: requests_of(fake_openai, SIGNED))
    told = json.dumps(fake_openai.requests[shared])
    assert KICKOFF in told, "the Wake-up wasn't told of the change that joined it"
    assert quiet_for(1, lambda: requests_of(fake_openai, KICKOFF)), (
        "the email that joined a waiting Wake-up also ran one of its own"
    )


def test_changes_on_sources_of_one_open_item_share_its_waiting_wake_up(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    account = connected(rpc, browser, fake_google, fake_openai)
    an_item_citing(account, "dana-thread", "docusign-thread", "legal-thread")
    first = Hold()
    fake_openai.reply(first, "Dana's email is read.", when=about(DANA))
    fake_openai.reply("The signed form and the kickoff are read.", when=about(SIGNED))
    arrives(fake_google, clock, account, "dana-thread", DANA)
    first.wait_reached()
    try:
        arrives(fake_google, clock, account, "docusign-thread", SIGNED)
        until(lambda: len(wake_ups("docusign-thread")) == 1)
        arrives(fake_google, clock, account, "legal-thread", KICKOFF)
        [legal] = until(lambda: wake_ups("legal-thread"))
        assert [legal] == wake_ups("docusign-thread")
    finally:
        first.release()

    [shared] = until(lambda: requests_of(fake_openai, SIGNED))
    assert KICKOFF in json.dumps(fake_openai.requests[shared])


def test_a_change_on_another_deal_starts_its_own_wake_up(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    account = connected(rpc, browser, fake_google, fake_openai)
    first = Hold()
    fake_openai.reply(first, "Dana's email is read.", when=about(DANA))
    fake_openai.reply("The signed form is read.", when=about(SIGNED))
    fake_openai.reply("Globex's email is read.", when=about(KICKOFF))
    arrives(fake_google, clock, account, "dana-thread", DANA)
    first.wait_reached()
    try:
        arrives(fake_google, clock, account, "dana-thread", SIGNED)
        until(lambda: len(wake_ups("dana-thread")) == 2)
        arrives(fake_google, clock, account, "globex-thread", KICKOFF)
        until(lambda: requests_of(fake_openai, KICKOFF))
        assert wake_ups("globex-thread")[0] not in wake_ups("dana-thread")
    finally:
        first.release()
