"""Connectors' Monitoring lines say in plain words how soon Atlas hears of a change, and what is
wrong when it doesn't: no engineer's words ("bounded", "cursor", "subscription") reach the user."""

import json
import re
import sqlite3
from collections.abc import Iterator
from contextlib import closing

import pytest

from atlas.api import google_source_health, graph_lifecycle, graph_source_health, source_handlers
from atlas.api.source_health import ACCESS_CHANGED, Health
from atlas.integrations import google_channel_bindings as google_channels
from atlas.integrations import google_event_bindings as google_bindings
from atlas.integrations import graph_event_bindings as graph_bindings
from atlas.integrations.errors import ProviderError
from atlas.integrations.google import GOOGLE_SCOPES
from atlas.integrations.microsoft import MICROSOFT_SCOPES
from atlas.store import db, source_positions
from atlas.store.connections import Connection, save_connection

ROUTE = "c" * 32
NOW = 10_000.0
ENGINEER = re.compile(
    r"bounded|cursor|subscription|resource|verified|push|watch|recovery|graph|incremental|"
    r"provider|tenant|retained|installed|claimed|observation|reauthoriz",
    re.IGNORECASE,
)


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(db.connect()) as database:
        yield database


def _account(database: sqlite3.Connection, provider: str) -> Connection:
    return save_connection(
        database, provider=provider, address="dana@acme.com", name="Dana", scopes=(), now=0
    )


def _plain(health: Health | None) -> Health:
    assert health is not None
    assert not ENGINEER.search(health.reason), health.reason
    return health


def _google(
    database: sqlite3.Connection, product: google_bindings.Product, *, push: bool
) -> Connection:
    account = _account(database, "google")
    google_bindings.save(
        ROUTE,
        google_bindings.Binding(
            account.id,
            product,
            ("INBOX",) if product == "gmail" else ("primary",),
            1,
            callback_url="https://atlas.example.com/events/google/" + ROUTE if push else None,
            topic="projects/atlas/topics/mail" if product == "gmail" else None,
            service_account="push@atlas.iam.gserviceaccount.com" if product == "gmail" else None,
        ),
    )
    return account


def _gmail_watch(database: sqlite3.Connection, account: Connection, expires: float) -> None:
    marker = {"historyId": "7", "expiration": str(int(expires * 1000)), "binding_revision": 1}
    source_positions.save(
        database, account.id, "google-watch:" + ROUTE, json.dumps(marker), None, 1, again_at=NOW
    )


def test_gmail_that_tells_atlas_says_new_mail_reaches_it_as_it_arrives(
    database: sqlite3.Connection,
) -> None:
    account = _google(database, "gmail", push=True)
    _gmail_watch(database, account, NOW + 3600)

    health = _plain(google_source_health.describe(database, account, "Gmail", NOW))

    assert health.state == "monitoring"
    assert "Gmail tells Atlas about new mail as it arrives." in health.reason


def test_a_gmail_watch_that_lapsed_says_what_atlas_misses_until_it_is_renewed(
    database: sqlite3.Connection,
) -> None:
    account = _google(database, "gmail", push=True)
    _gmail_watch(database, account, NOW - 1)

    health = _plain(google_source_health.describe(database, account, "Gmail", NOW))

    assert health.state == "interrupted"
    assert health.reason.startswith("Gmail stopped telling Atlas about new mail.")
    assert health.reason.endswith("when it starts and while it works.")


def test_gmail_not_yet_telling_atlas_needs_setup_and_says_so(
    database: sqlite3.Connection,
) -> None:
    account = _google(database, "gmail", push=True)
    source_positions.save(database, account.id, "google-watch:" + ROUTE, None, None, 1, again_at=1)

    health = _plain(google_source_health.describe(database, account, "Gmail", NOW))

    assert health.state == "needs_setup"
    assert "Gmail isn't telling Atlas about new mail yet." in health.reason


@pytest.mark.parametrize(
    ("push", "state", "said"),
    [
        (True, "monitoring", "Calendar tells Atlas about changes as they happen."),
        (False, "none", "Calendar doesn't tell Atlas of changes, so Atlas reads it when it starts"),
    ],
)
def test_a_google_calendar_says_how_soon_atlas_hears_of_a_change(
    database: sqlite3.Connection, push: bool, state: str, said: str
) -> None:
    account = _google(database, "calendar", push=push)
    key = "google:" + ROUTE + ":primary"
    source_positions.save(database, account.id, key, "sync-1", None, 1, again_at=NOW + 60)
    if push:
        google_channels.save(
            google_channels.Channel(
                "e" * 32, ROUTE, "primary", "res-1", "token", NOW + 3600, account.id, 1
            )
        )

    health = _plain(google_source_health.describe(database, account, "Calendar", NOW))

    assert health.state == state
    assert said in health.reason


def test_a_google_calendar_before_its_first_read_says_so(database: sqlite3.Connection) -> None:
    account = _google(database, "calendar", push=True)

    health = _plain(google_source_health.describe(database, account, "Calendar", NOW))

    assert health.state == "needs_setup"
    assert health.reason == "Atlas hasn't finished its first read of Calendar yet."


def test_google_with_nothing_set_up_to_tell_atlas_never_claims_it_does(
    database: sqlite3.Connection,
) -> None:
    # A Google account no change notice was set up for (a run on the user's own computer, or one
    # whose setup lapsed): Atlas has read the mailbox once, and nothing tells it of new mail.
    account = save_connection(
        database,
        provider="google",
        address="dana@acme.com",
        name="Dana",
        scopes=GOOGLE_SCOPES,
        now=0,
    )
    source_positions.save(
        database, account.id, "mail", "7", None, NOW - 60, again_at=source_positions.UNTIL_WOKEN
    )

    health = {h.product: h for h in source_handlers.describe(database, None, NOW).connections}

    assert (health["Gmail"].state, health["Gmail"].reason) == (
        "none",
        "Gmail doesn't tell Atlas of new mail here, so Atlas checks it every few minutes.",
    )
    for product in ("Calendar", "Drive"):
        assert (health[product].state, health[product].reason) == (
            "none",
            f"{product} doesn't tell Atlas of changes here, so Atlas looks at it only while it "
            "works.",
        )
    assert health["Gmail"].last_observed_at == NOW - 60


def test_a_google_app_with_no_change_notices_says_atlas_reads_it_while_it_works(
    database: sqlite3.Connection,
) -> None:
    account = _account(database, "google")

    health = _plain(google_source_health.describe(database, account, "Contacts", NOW))

    assert health.state == "none"


def _graph(
    database: sqlite3.Connection, product: graph_bindings.GraphProduct, *, expires: float
) -> Connection:
    account = _account(database, "microsoft")
    graph_bindings.save(
        ROUTE,
        graph_bindings.Binding(
            connection_id=account.id,
            resource={"calendar": "me/events", "teams": "chats/c1/messages"}[product],
            product=product,
            client_state="s" * 32,
            subscription_id="sub-1",
            revision=1,
            notification_url="https://atlas.example.com/events/graph/" + ROUTE,
            expires_at=expires,
        ),
    )
    return account


def test_a_microsoft_calendar_that_tells_atlas_says_so(database: sqlite3.Connection) -> None:
    account = _graph(database, "calendar", expires=NOW + 3600)
    key = "graph:" + ROUTE + ":1"
    source_positions.save(database, account.id, key, "delta-1", None, NOW - 5, again_at=NOW + 60)

    health = _plain(graph_source_health.describe(database, account, "Calendar", NOW))

    assert health.state == "monitoring"
    assert "Calendar tells Atlas about changes as they happen." in health.reason


def test_a_microsoft_calendar_whose_notices_ran_out_says_atlas_is_renewing_them(
    database: sqlite3.Connection,
) -> None:
    account = _graph(database, "calendar", expires=NOW - 1)
    key = "graph:" + ROUTE + ":1"
    source_positions.save(database, account.id, key, "delta-1", None, NOW - 5, again_at=NOW + 60)

    health = _plain(graph_source_health.describe(database, account, "Calendar", NOW))

    assert health.state == "interrupted"
    assert health.reason.startswith("Microsoft stopped telling Atlas about changes to Calendar")


def test_microsoft_before_its_first_read_and_with_nothing_set_up_say_so(
    database: sqlite3.Connection,
) -> None:
    account = _graph(database, "calendar", expires=NOW + 3600)

    first = _plain(graph_source_health.describe(database, account, "Calendar", NOW))
    nothing = _plain(graph_source_health.describe(database, account, "OneDrive", NOW))
    silent = _plain(graph_source_health.describe(database, account, "Contacts", NOW))

    assert (first.state, first.reason) == (
        "needs_setup",
        "Atlas hasn't finished its first read of Calendar yet.",
    )
    assert (nothing.state, nothing.reason) == (
        "none",
        "OneDrive doesn't tell Atlas of changes here, so Atlas looks at it only while it works.",
    )
    assert silent.state == "none"


def test_microsoft_with_nothing_set_up_to_tell_atlas_never_says_atlas_sets_it_up(
    database: sqlite3.Connection,
) -> None:
    # A Microsoft account no change notice was set up for (a run on the user's own computer, or
    # one whose setup never happened): nothing here sets one up, so no line promises it will.
    account = save_connection(
        database,
        provider="microsoft",
        address="dana@acme.com",
        name="Dana",
        scopes=MICROSOFT_SCOPES,
        now=0,
    )
    source_positions.save(
        database, account.id, "mail", "7", None, NOW - 60, again_at=source_positions.UNTIL_WOKEN
    )

    health = {h.product: h for h in source_handlers.describe(database, None, NOW).connections}

    told_by_notices = [p for p in health if p in {"Outlook", "Calendar", "OneDrive", "Teams"}]
    assert told_by_notices == ["Outlook", "Calendar", "OneDrive", "Teams"]
    assert (health["Outlook"].state, health["Outlook"].reason) == (
        "none",
        "Outlook doesn't tell Atlas of new mail here, so Atlas checks it every few minutes.",
    )
    for product in told_by_notices[1:]:
        said = health[product]
        assert (said.state, said.reason) == (
            "none",
            f"{product} doesn't tell Atlas of changes here, so Atlas looks at it only while it "
            "works.",
        ), product
    assert health["Outlook"].last_observed_at == NOW - 60


def test_a_google_source_that_failed_leads_with_a_plain_line_and_keeps_googles_words(
    database: sqlite3.Connection,
) -> None:
    account = _google(database, "calendar", push=True)
    key = "google:" + ROUTE + ":primary"
    source_positions.save(database, account.id, key, "sync-1", None, 1, again_at=NOW + 60)
    refused = ProviderError("token_refused", "Google no longer accepts Atlas's sign-in.")
    source_positions.problem(database, account.id, key, str(refused), NOW)

    health = _plain(google_source_health.describe(database, account, "Calendar", NOW))

    assert health.state == "interrupted"
    assert health.reason == (
        "Atlas couldn't reach Calendar: Google no longer accepts Atlas's sign-in."
    )


@pytest.mark.parametrize("event", ["subscriptionRemoved", "reauthorizationRequired"])
def test_microsoft_asking_atlas_to_start_again_says_so_in_plain_words(
    database: sqlite3.Connection, event: str
) -> None:
    account = _graph(database, "calendar", expires=NOW + 3600)
    key = "graph:" + ROUTE + ":1"
    source_positions.save(database, account.id, key, "delta-1", None, NOW - 5, again_at=NOW + 60)
    graph_lifecycle.receive(database, account.id, key, event, NOW)

    health = _plain(graph_source_health.describe(database, account, "Calendar", NOW))

    assert health.state == "interrupted"
    assert health.reason.startswith("Microsoft stopped telling Atlas about changes to Calendar.")
    assert health.reason.endswith("when it starts and while it works.")


def test_a_changed_permission_reads_plainly_on_connectors(database: sqlite3.Connection) -> None:
    # What a Microsoft or Google read stops with when what Atlas may read there changed.
    account = _graph(database, "calendar", expires=NOW + 3600)
    key = "graph:" + ROUTE + ":1"
    source_positions.save(database, account.id, key, "delta-1", None, NOW - 5, again_at=NOW + 60)
    stopped = ProviderError("not_allowed", ACCESS_CHANGED)
    source_positions.problem(database, account.id, key, str(stopped), NOW)

    health = _plain(graph_source_health.describe(database, account, "Calendar", NOW))

    assert health.state == "interrupted"
    assert health.reason == "Atlas couldn't reach Calendar: " + ACCESS_CHANGED
