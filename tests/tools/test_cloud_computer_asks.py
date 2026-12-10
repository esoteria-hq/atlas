"""Asking the run's cloud computer: an ask only a whole cloud computer answers is never sent to
Atlas's Chrome, but refused in words."""

import asyncio
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime

import pytest

from atlas.integrations.cloud_computer import CloudComputer, CloudComputerError
from atlas.memory.store import MemoryStore
from atlas.store import sessions, tasks
from atlas.store.db import connect
from atlas.tools.cloud_computer_asks import (
    ask_cloud_computer,
    ask_whole_cloud_computer,
    run_asker,
    task_asker,
)
from atlas.tools.no_cloud_computer import NO_WHOLE_CLOUD_COMPUTER
from atlas.tools.registry import ToolContext
from atlas.tools.tool_context import RunContext, ServiceContext
from tests.api.cloud_computers import name_atlas_chrome, name_cloud_computer
from tests.fakes.fake_cloud_computer import ADDRESS, KEY, FakeCloudComputer


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as opened:
        yield opened


def _context(database: sqlite3.Connection, fake: FakeCloudComputer) -> ToolContext:
    client = CloudComputer(ADDRESS, KEY, transport=fake, wait=fake.wait)
    return ToolContext(
        "atlas-chrome-asks",
        MemoryStore(),
        database,
        services=ServiceContext(cloud_computer=client),
        run_state=RunContext(trigger="chat"),
    )


def test_an_ask_of_the_cloud_computers_files_never_reaches_atlas_chrome(
    database: sqlite3.Connection,
) -> None:
    name_atlas_chrome()
    fake = FakeCloudComputer()

    with pytest.raises(CloudComputerError, match="only browses") as refused:
        asyncio.run(
            ask_whole_cloud_computer(
                _context(database, fake),
                lambda computer, asker: computer.read_file("notes.txt", asker=asker),
            )
        )

    assert str(refused.value) == NO_WHOLE_CLOUD_COMPUTER
    assert fake.requests == []


def test_a_browser_ask_reaches_atlas_chrome_with_nothing_asked_first(
    database: sqlite3.Connection,
) -> None:
    name_atlas_chrome()
    fake = FakeCloudComputer()
    fake.page("https://acme.com", title="Acme", snapshot="Acme")

    page = asyncio.run(
        ask_cloud_computer(
            _context(database, fake),
            lambda computer, asker: computer.navigate("https://acme.com", asker),
        )
    )

    assert page.title == "Acme"
    assert [r.path for r in fake.requests] == ["/browser/navigate"]


def test_a_whole_cloud_computer_answers_an_ask_of_its_files(
    database: sqlite3.Connection,
) -> None:
    name_cloud_computer()
    fake = FakeCloudComputer()
    fake.file("work/notes.txt", b"Acme renews in March.")

    content = asyncio.run(
        ask_whole_cloud_computer(
            _context(database, fake),
            lambda computer, asker: computer.read_file("work/notes.txt", asker=asker),
        )
    )

    assert content == b"Acme renews in March."


def test_a_chats_next_message_chains_browser_asks_but_not_whole_computer_asks(
    database: sqlite3.Connection,
) -> None:
    name_cloud_computer()
    fake = FakeCloudComputer()
    fake.page("https://acme.com", title="Acme", snapshot="Acme")
    fake.file("work/notes.txt", b"Acme renews in March.")
    sessions.create_session(database, "chat-1", source="chat", model="gpt", now=1.0)
    first_msg = sessions.add_message(
        database, "chat-1", sessions.Message("user", "Open acme.com"), now=1.0
    )
    first = tasks.begin(
        database,
        session_id="chat-1",
        message_id=first_msg,
        instruction="Open acme.com",
        trigger="chat",
        toolset="chat",
        owner="atlas",
        now=1.0,
    )
    tasks.finish(database, first, "completed", now=2.0, result="Opened")
    second_msg = sessions.add_message(
        database, "chat-1", sessions.Message("user", "Read notes"), now=3.0
    )
    second = tasks.begin(
        database,
        session_id="chat-1",
        message_id=second_msg,
        instruction="Read notes",
        trigger="chat",
        toolset="chat",
        owner="atlas",
        now=3.0,
    )
    client = CloudComputer(ADDRESS, KEY, transport=fake, wait=fake.wait)
    context = ToolContext(
        "chat-1",
        MemoryStore(),
        database,
        clock=lambda: datetime.fromtimestamp(3.0, tz=UTC),
        services=ServiceContext(cloud_computer=client),
        run_state=RunContext(trigger="chat", task=second),
    )

    assert run_asker(context).task_id == first.id
    assert run_asker(context).epoch == first.epoch + second.epoch
    assert task_asker(context).task_id == second.id
    assert task_asker(context).epoch == second.epoch

    asyncio.run(
        ask_cloud_computer(
            context, lambda computer, asker: computer.navigate("https://acme.com", asker)
        )
    )
    asyncio.run(
        ask_whole_cloud_computer(
            context, lambda computer, asker: computer.read_file("work/notes.txt", asker=asker)
        )
    )

    [nav] = [r for r in fake.requests if r.path == "/browser/navigate"]
    [read] = [r for r in fake.requests if r.path == "/files/read"]
    assert nav.body["task_id"] == first.id
    assert read.body["task_id"] == second.id


def test_shell_action_evidence_reads_named_files_on_the_messages_own_task(
    database: sqlite3.Connection,
) -> None:
    from atlas.tools.action_evidence import inspect_action

    name_cloud_computer()
    fake = FakeCloudComputer()
    fake.file("work/notes.txt", b"Acme renews in March.")
    sessions.create_session(database, "chat-shell", source="chat", model="gpt", now=1.0)
    first_msg = sessions.add_message(
        database, "chat-shell", sessions.Message("user", "Open acme.com"), now=1.0
    )
    first = tasks.begin(
        database,
        session_id="chat-shell",
        message_id=first_msg,
        instruction="Open acme.com",
        trigger="chat",
        toolset="chat",
        owner="atlas",
        now=1.0,
    )
    tasks.finish(database, first, "completed", now=2.0, result="Opened")
    second_msg = sessions.add_message(
        database, "chat-shell", sessions.Message("user", "Run script"), now=3.0
    )
    second = tasks.begin(
        database,
        session_id="chat-shell",
        message_id=second_msg,
        instruction="Run script",
        trigger="chat",
        toolset="chat",
        owner="atlas",
        now=3.0,
    )
    client = CloudComputer(ADDRESS, KEY, transport=fake, wait=fake.wait)
    context = ToolContext(
        "chat-shell",
        MemoryStore(),
        database,
        clock=lambda: datetime.fromtimestamp(3.0, tz=UTC),
        services=ServiceContext(cloud_computer=client),
        run_state=RunContext(trigger="chat", task=second),
    )

    evidence = asyncio.run(inspect_action("Shell", {"command": "cat work/notes.txt"}, context))

    assert evidence["context"]["files_it_names"][0]["content"] == "Acme renews in March."
    file_tasks = {
        r.body["task_id"] for r in fake.requests if r.path in {"/files/info", "/files/read"}
    }
    assert file_tasks == {second.id}


def _chained_chat(database: sqlite3.Connection, session_id: str) -> tuple[tasks.Task, tasks.Task]:
    sessions.create_session(database, session_id, source="chat", model="gpt", now=1.0)
    first_msg = sessions.add_message(
        database, session_id, sessions.Message("user", "Open acme.com"), now=1.0
    )
    first = tasks.begin(
        database,
        session_id=session_id,
        message_id=first_msg,
        instruction="Open acme.com",
        trigger="chat",
        toolset="chat",
        owner="atlas",
        now=1.0,
    )
    tasks.finish(database, first, "completed", now=2.0, result="Opened")
    second_msg = sessions.add_message(
        database, session_id, sessions.Message("user", "Carry on"), now=3.0
    )
    second = tasks.begin(
        database,
        session_id=session_id,
        message_id=second_msg,
        instruction="Carry on",
        trigger="chat",
        toolset="chat",
        owner="atlas",
        now=3.0,
    )
    return first, second


def test_site_sends_look_for_sent_on_a_borrowed_browser_claims_browser_only(
    database: sqlite3.Connection,
) -> None:
    from atlas.approvals import site_sends
    from atlas.connections.reach import Using
    from atlas.integrations.cloud_computer import Asker, Parked, ParkedField
    from atlas.integrations.providers import Providers
    from atlas.store import action_reviews, approvals

    name_cloud_computer()
    fake = FakeCloudComputer()
    url = "https://acme.com/messages"
    body = "Confirming the renewal terms for next quarter."
    fake.page(url, title="Acme Messages", snapshot=f"Sent: {body}")
    first, second = _chained_chat(database, "chat-send")
    client = CloudComputer(ADDRESS, KEY, transport=fake, wait=fake.wait)
    asyncio.run(client.claim_task(Asker("chat-send", "chat", first.id, first.epoch)))
    card = site_sends.propose_browser_send(
        database,
        session_id="chat-send",
        tool_call_id="call-send",
        parked=Parked("park-1", url, "Acme Messages", "Send", [ParkedField("Message", body)], ""),
        summary="Send renewal note",
        now=3.0,
    )
    action_reviews.bind(database, card.id, second)
    approvals.start_sending(database, card.id, card.payload, now=3.5)
    approvals.finish(database, card.id, "unknown", problem="Timed out")
    unknown_card = approvals.find_card(database, card.id)
    assert unknown_card is not None
    before = len(fake.requests)

    using = Using(
        database,
        Providers(),
        lambda: datetime.fromtimestamp(4.0, tz=UTC),
        cloud_computer=client,
    )
    asyncio.run(site_sends.look_for_sent(unknown_card, using))

    claims = [
        r.body
        for r in fake.requests[before:]
        if r.path == "/tasks/claim" and r.body["task_id"] == first.id
    ]
    assert claims and all(c.get("browser_only") is True for c in claims), claims
    assert fake.fences.refused("/coding/status", {"task_id": first.id, "epoch": 1}) is None


def test_checkout_pay_on_a_borrowed_browser_claims_browser_only(
    database: sqlite3.Connection,
) -> None:
    from atlas.approvals import checkouts
    from atlas.integrations.cloud_computer import Asker
    from atlas.store import action_reviews, approvals
    from tests.integrations.test_cloud_computer_checkout import one_time_card

    name_cloud_computer()
    fake = FakeCloudComputer()
    fake.page(
        "https://saastr.example/checkout",
        title="Checkout · SaaStr",
        snapshot="Total $399.00\n[7] Pay now",
    )
    first, second = _chained_chat(database, "chat-buy")
    client = CloudComputer(ADDRESS, KEY, transport=fake, wait=fake.wait)
    asyncio.run(client.claim_task(Asker("chat-buy", "chat", first.id, first.epoch)))
    context = ToolContext(
        "chat-buy",
        MemoryStore(),
        database,
        clock=lambda: datetime.fromtimestamp(3.0, tz=UTC),
        services=ServiceContext(cloud_computer=client),
        run_state=RunContext(trigger="chat", task=second),
    )
    browsing = run_asker(context)
    card = approvals.create_card(
        database,
        session_id="chat-buy",
        tool_call_id="call-buy",
        connection_id=None,
        account="Ramp",
        kind="finance.buy",
        payload={
            "provider": "ramp",
            "merchant": "SaaStr",
            "amount": {"display": "$399.00", "amount_minor": 39900, "currency": "USD"},
            "checkout": {
                "url": "https://saastr.example/checkout",
                "title": "Checkout · SaaStr",
                "button": "Pay now",
                "pay_button": 7,
                "evidence": "d1",
                "task_id": browsing.task_id,
                "epoch": browsing.epoch,
            },
        },
        summary="Buy SaaStr ticket",
        now=3.0,
    )
    action_reviews.bind(database, card.id, second)
    before = len(fake.requests)

    asyncio.run(
        checkouts.pay(card, client, one_time_card(), valid_until="2027-01", database=database)
    )

    claims = [
        r.body
        for r in fake.requests[before:]
        if r.path == "/tasks/claim" and r.body["task_id"] == first.id
    ]
    assert claims and all(c.get("browser_only") is True for c in claims), claims
    assert fake.fences.refused("/coding/status", {"task_id": first.id, "epoch": 1}) is None
