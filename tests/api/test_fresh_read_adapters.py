"""Each source family's fresh-read adapter, read against its provider's fake: what it read, or the
outcome it raises (`fresh_reads`), and never a change to the task's state; what the work does
next is the policy's (tests/api/test_fresh_reads.py, .scratch/fresh-reads/issues/04)."""

import sqlite3
from collections.abc import AsyncIterator, Iterator
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pytest

from atlas.api import (
    business_event_context,
    device_event_context,
    google_event_context,
    graph_event_context,
    linear_event_context,
    mail_event_context,
    slack_event_context,
)
from atlas.api.fresh_reads import Fresh, Gone, Transient, Unreadable
from atlas.authority import AuthorityChanged
from atlas.config import Efforts, LanguageModelConfig
from atlas.connections.reach import Using
from atlas.harness.agent import Agent
from atlas.integrations import google_event_bindings
from atlas.integrations.errors import ProviderError
from atlas.integrations.google import GOOGLE_SCOPES
from atlas.integrations.providers import Providers
from atlas.integrations.tokens import save_tokens
from atlas.proactive import events
from atlas.store import device_source_bootstraps, device_watches, devices, observations, tasks
from atlas.store.connections import Connection, save_connection
from atlas.store.db import connect
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.google_calendar import Event
from tests.fakes.google_comments import DriveComment
from tests.fakes.google_data import GOOGLE_DOC, DriveFile, Mail

pytestmark = pytest.mark.anyio

# What an adapter raises once what admitted the work no longer holds: its own Gone, or the
# authority check every request runs; the policy fences either.
_FENCED = (Gone, AuthorityChanged)

NOW = 1791532800.0
ROUTE = "b" * 32
ADDRESS = "dana@acme.com"


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as database:
        yield database


@dataclass
class Google:
    fake: FakeGoogle
    using: Using
    account: Connection


@pytest.fixture
async def google(database: sqlite3.Connection) -> AsyncIterator[Google]:
    """Dana's Google account, connected, its provider the fake."""
    fake = FakeGoogle()
    account = save_connection(
        database,
        provider="google",
        address=ADDRESS,
        name="Dana",
        scopes=tuple(GOOGLE_SCOPES),
        now=NOW,
    )
    save_tokens(account.id, fake.signed_in(ADDRESS))
    providers = Providers(fake.provider())
    try:
        yield Google(
            fake, Using(database, providers, lambda: datetime.fromtimestamp(NOW, UTC)), account
        )
    finally:
        await providers.aclose()


@pytest.fixture
def agent(database: sqlite3.Connection, fake_openai: FakeOpenAI) -> Agent:
    return Agent(
        database,
        fake_openai.client(),
        language_model=LanguageModelConfig(
            model="gpt-6-luna",
            effort=Efforts(
                run="high",
                compression_summary="high",
                memory_upkeep="high",
                title="none",
                rolodex="low",
                vision="medium",
            ),
            compress_at_tokens=250_000,
        ),
        profile="dana",
        clock=lambda: datetime.fromtimestamp(NOW, UTC),
    )


@pytest.fixture
def task(agent: Agent, database: sqlite3.Connection) -> tasks.Task:
    """Event work admitted and claimed by this run, as the policy hands it to the adapter."""
    noticed = observations.Observation("linear.issue", "noticed", "ISSUE-0", "v1", NOW, {})
    task_id = events.enqueue(agent, database, noticed, NOW)
    assert task_id is not None
    claimed = tasks.claim(database, task_id, "engine", now=NOW)
    assert claimed is not None
    return claimed


def _unchanged(database: sqlite3.Connection, task: tasks.Task) -> bool:
    found = tasks.find(database, task.id)
    return (
        found is not None
        and (found.status, found.wait_reason) == (task.status, task.wait_reason)
        and tasks.fenced_because(database, task.id) is None
        and database.execute("SELECT COUNT(*) FROM stuck_cards").fetchone() == (0,)
    )


def _mail_change(account: Connection, thread_id: str) -> observations.Observation:
    return observations.Observation(
        "mail.changed",
        account.id,
        f"{thread_id}-1",
        "v1",
        NOW,
        {"message": {"thread_id": thread_id}},
    )


async def test_mail_reads_the_whole_conversation_and_says_attachments_were_left_out(
    database: sqlite3.Connection, google: Google, task: tasks.Task
) -> None:
    google.fake.mailbox(ADDRESS).add(
        Mail(
            "thread-1",
            "Lee <lee@northwind.com>",
            "Pilot pricing",
            text="Can we start Monday?",
            attachments=[("terms.pdf", 2048)],
        ),
    )

    fresh = await mail_event_context.read(
        google.using, task, _mail_change(google.account, "thread-1"), None
    )

    assert isinstance(fresh, Fresh)
    assert "Can we start Monday?" in str(fresh.context["current_thread"])
    assert fresh.left_out == ["attachments are listed, not opened"]
    assert _unchanged(database, task)


async def test_mail_the_account_can_no_longer_read_is_unreadable_in_its_own_sentence(
    database: sqlite3.Connection, task: tasks.Task
) -> None:
    account = save_connection(
        database, provider="google", address=ADDRESS, name="Dana", scopes=(), now=NOW
    )
    nothing_set_up = Using(database, Providers(), lambda: datetime.fromtimestamp(NOW, UTC))

    with pytest.raises(Unreadable) as raised:
        await mail_event_context.read(nothing_set_up, task, _mail_change(account, "t"), None)

    assert raised.value.sentence == mail_event_context.ACCESS_CHANGED
    assert _unchanged(database, task)


async def test_mail_gmail_refusing_raises_its_provider_error(
    database: sqlite3.Connection, google: Google, task: tasks.Task
) -> None:
    google.fake.mailbox(ADDRESS).add(Mail("thread-1", "Lee <lee@northwind.com>", "Pilot"))
    google.fake.refuse_gmail(ADDRESS, 403)

    with pytest.raises(ProviderError):
        await mail_event_context.read(
            google.using, task, _mail_change(google.account, "thread-1"), None
        )

    assert _unchanged(database, task)


def _calendar_change(account: Connection, item: str) -> observations.Observation:
    google_event_bindings.save(
        ROUTE, google_event_bindings.Binding(account.id, "calendar", ("primary",), 1)
    )
    return observations.Observation(
        "google.calendar",
        account.id,
        f"primary:{item}",
        "v1",
        NOW,
        {
            "route": ROUTE,
            "binding_revision": 1,
            "account_grants": observations.grants_of(account),
            "selected_resource": "primary",
            "item": item,
        },
    )


async def test_google_reads_the_selected_event_as_it_is_now(
    database: sqlite3.Connection, google: Google, task: tasks.Task
) -> None:
    start = datetime.fromtimestamp(NOW, UTC) + timedelta(days=1)
    google.fake.calendar(ADDRESS).add(
        Event("event-1", "Pilot kickoff", start, start + timedelta(hours=1))
    )
    observation = _calendar_change(google.account, "event-1")

    fresh = await google_event_context.read(google.using, task, observation, None)

    assert "Pilot kickoff" in str(fresh.context)
    assert google_event_context.bound(database, observation)
    assert _unchanged(database, task)


async def test_google_reads_a_document_with_its_open_comments_as_they_are_now(
    google: Google, task: tasks.Task
) -> None:
    ask = "Can you approve the pricing section by Thursday so legal can sign off?"
    google.fake.drive(ADDRESS).add(
        DriveFile(
            "proposal",
            "Northwind pilot proposal",
            GOOGLE_DOC,
            text="$18,000 for the 90-day pilot",
            comments=[
                DriveComment("c1", "Lee Park", ask, "2026-11-19T09:00:00.000Z", mentions=[ADDRESS]),
                DriveComment(
                    "c2", "Lee Park", "Typo in Scope.", "2026-11-18T09:00:00.000Z", resolved=True
                ),
            ],
        )
    )
    google_event_bindings.save(
        ROUTE,
        google_event_bindings.Binding(
            google.account.id, "drive", (google_event_bindings.WHOLE_DRIVE,), 1
        ),
    )
    observation = observations.Observation(
        "google.drive",
        google.account.id,
        "proposal",
        "v1",
        NOW,
        {
            "route": ROUTE,
            "binding_revision": 1,
            "account_grants": observations.grants_of(google.account),
            "selected_resource": google_event_bindings.WHOLE_DRIVE,
            "item": "proposal",
        },
    )

    fresh = await google_event_context.read(google.using, task, observation, None)

    [remark] = fresh.context["open_comments"]["remarks"]
    assert (remark["author"], remark["said"], remark["mentions"]) == ("Lee Park", ask, ["you"])


async def test_google_reads_a_document_without_its_comments_when_drive_fails_to_list_them(
    google: Google, task: tasks.Task
) -> None:
    google.fake.drive(ADDRESS).add(
        DriveFile(
            "proposal",
            "Northwind pilot proposal",
            GOOGLE_DOC,
            text="$18,000 for the 90-day pilot",
            comments=[DriveComment("c1", "Lee Park", "Approve?", "2026-11-19T09:00:00.000Z")],
            comments_failing=[500],
        )
    )
    google_event_bindings.save(
        ROUTE,
        google_event_bindings.Binding(
            google.account.id, "drive", (google_event_bindings.WHOLE_DRIVE,), 1
        ),
    )
    observation = observations.Observation(
        "google.drive",
        google.account.id,
        "proposal",
        "v1",
        NOW,
        {
            "route": ROUTE,
            "binding_revision": 1,
            "account_grants": observations.grants_of(google.account),
            "selected_resource": google_event_bindings.WHOLE_DRIVE,
            "item": "proposal",
        },
    )

    fresh = await google_event_context.read(google.using, task, observation, None)

    assert "$18,000 for the 90-day pilot" in str(fresh.context)
    assert "open_comments" not in fresh.context


def _drive_change(account: Connection, file_id: str) -> observations.Observation:
    google_event_bindings.save(
        ROUTE,
        google_event_bindings.Binding(account.id, "drive", (google_event_bindings.WHOLE_DRIVE,), 1),
    )
    return observations.Observation(
        "google.drive",
        account.id,
        file_id,
        "v1",
        NOW,
        {
            "route": ROUTE,
            "binding_revision": 1,
            "account_grants": observations.grants_of(account),
            "selected_resource": google_event_bindings.WHOLE_DRIVE,
            "item": file_id,
        },
    )


async def test_google_a_users_own_document_drive_no_longer_shows_atlas_reads_through_docs(
    database: sqlite3.Connection, google: Google, task: tasks.Task
) -> None:
    google.fake.drive(ADDRESS).add(
        DriveFile(
            "proposal",
            "Northwind pilot proposal",
            GOOGLE_DOC,
            text="$18,000 for the 90-day pilot",
            comments=[DriveComment("c1", "Lee Park", "Approve?", "2026-11-19T09:00:00.000Z")],
            given_to_atlas=False,
        )
    )

    fresh = await google_event_context.read(
        google.using, task, _drive_change(google.account, "proposal"), None
    )

    assert "$18,000 for the 90-day pilot" in str(fresh.context)
    assert "open_comments" not in fresh.context
    assert _unchanged(database, task)


async def test_google_another_of_the_users_own_files_drive_no_longer_shows_atlas_reads_absent(
    database: sqlite3.Connection, google: Google, task: tasks.Task
) -> None:
    google.fake.drive(ADDRESS).add(
        DriveFile("contract", "Q3 contract.pdf", "application/pdf", given_to_atlas=False)
    )

    fresh = await google_event_context.read(
        google.using, task, _drive_change(google.account, "contract"), None
    )

    assert fresh.context["source_absent"] is True
    assert fresh.context["current_resource"] is None
    assert _unchanged(database, task)


async def test_google_an_item_outside_its_binding_is_fenced(
    database: sqlite3.Connection, google: Google, task: tasks.Task
) -> None:
    observation = _calendar_change(google.account, "event-1")
    outside = observations.Observation(
        observation.source,
        observation.connection_id,
        observation.resource,
        "v1",
        NOW,
        {**observation.context, "selected_resource": "team-calendar"},
    )

    with pytest.raises(_FENCED):
        await google_event_context.read(google.using, task, outside, None)

    assert _unchanged(database, task)


async def test_google_a_binding_removed_is_no_longer_bound(
    database: sqlite3.Connection, google: Google, task: tasks.Task
) -> None:
    observation = _calendar_change(google.account, "event-1")
    google_event_bindings.remove_connection(google.account.id)

    assert not google_event_context.bound(database, observation)
    with pytest.raises(Gone):
        await google_event_context.read(google.using, task, observation, None)


async def test_graph_with_no_binding_is_fenced(
    database: sqlite3.Connection, google: Google, task: tasks.Task
) -> None:
    observation = observations.Observation(
        "graph.calendar",
        google.account.id,
        "me/events/1",
        "v1",
        NOW,
        {"route": ROUTE, "binding_revision": 1},
    )

    assert not graph_event_context.bound(database, observation)
    with pytest.raises(_FENCED):
        await graph_event_context.read(google.using, task, observation, None)
    assert _unchanged(database, task)


async def test_slack_and_linear_with_no_binding_are_gone(
    database: sqlite3.Connection, google: Google, task: tasks.Task
) -> None:
    slack = observations.Observation(
        "slack.thread", google.account.id, "C1:1.0", "v1", NOW, {"route": ROUTE}
    )
    linear = observations.Observation("linear.issue", google.account.id, "ISSUE-1", "v1", NOW, {})

    assert not slack_event_context.bound(database, slack)
    assert not linear_event_context.bound(database, linear)
    with pytest.raises(Gone, match=slack_event_context.CHANGED):
        await slack_event_context.read(google.using, task, slack, None)
    with pytest.raises(Gone, match=linear_event_context.CHANGED):
        await linear_event_context.read(google.using, task, linear, None)
    assert _unchanged(database, task)


async def test_business_with_its_connection_gone_is_gone(
    database: sqlite3.Connection, task: tasks.Task
) -> None:
    observation = observations.Observation(
        "business.changed", "removed-connection", "crm:deal:1", "v1", NOW, {}
    )
    nothing = Using(database, Providers(), lambda: datetime.fromtimestamp(NOW, UTC))

    with pytest.raises(Gone, match=business_event_context.GONE):
        await business_event_context.read(nothing, task, observation, None)
    assert _unchanged(database, task)


def _device_change(
    database: sqlite3.Connection, *, enabled: bool = True
) -> observations.Observation:
    devices.seen(
        database, "mac-1", name="Dana's Mac", platform="macos", connectors=["apple_notes"], now=NOW
    )
    scope = device_source_bootstraps.observe(database, "mac-1", ["apple_notes"], changed=True)
    assert scope is not None
    watch = device_watches.save(
        database, "mac-1", "apple_notes", "note-1", scope, enabled, None, None, None, NOW
    )
    return observations.Observation(
        "device.note",
        "device:mac-1",
        "note-1",
        "v1",
        NOW,
        {
            "watch_id": watch.id,
            "watch_revision": watch.revision,
            "device_id": "mac-1",
            "connector": "apple_notes",
        },
    )


async def test_device_offline_is_transient_and_says_how_to_bring_it_back(
    database: sqlite3.Connection, task: tasks.Task
) -> None:
    using = Using(database, Providers(), lambda: datetime.fromtimestamp(NOW, UTC))

    with pytest.raises(Transient) as raised:
        await device_event_context.read(using, task, _device_change(database), None)

    assert raised.value.reason == device_event_context.OFFLINE
    assert raised.value.sentence and "Open Atlas on that Device" in raised.value.sentence
    assert _unchanged(database, task)
