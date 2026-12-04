"""Settings never says an app is monitoring when nothing is listening: an expired Google channel,
a binding that tells Atlas nothing, Outlook mail with nothing set up to tell Atlas, a failing
Outlook meeting wake, a Mac source with nothing watching it."""

from contextlib import closing

from atlas.api import device_source_health
from atlas.api.source_handlers import describe
from atlas.integrations import google_channel_bindings as channels
from atlas.integrations import google_event_bindings as bindings
from atlas.integrations import graph_event_bindings as graph_bindings
from atlas.store import db, device_source_bootstraps, device_watches, devices, source_positions
from atlas.store.connections import Connection, save_connection

ROUTE = "c" * 32
CHANNEL = "d" * 32
CALENDAR = "rep@acme.com"


def _google(database: db.sqlite3.Connection) -> Connection:
    return save_connection(
        database,
        provider="google",
        address="rep@acme.com",
        name="Rep",
        scopes=("https://www.googleapis.com/auth/calendar",),
        now=0,
    )


def _health(database: db.sqlite3.Connection, product: str, now: float) -> tuple[str, str]:
    found = next(h for h in describe(database, None, now).connections if h.product == product)
    return found.state, found.reason


def _calendar(database: db.sqlite3.Connection, account: Connection, *, push: bool) -> None:
    bindings.save(
        ROUTE,
        bindings.Binding(
            account.id,
            "calendar",
            (CALENDAR,),
            1,
            callback_url="https://atlas.example.com/events/google/" + ROUTE if push else "",
        ),
    )
    source_positions.save(
        database, account.id, f"google:{ROUTE}:{CALENDAR}", "sync-1", None, 1_000, again_at=1_500
    )


def test_a_calendar_whose_notice_channel_expired_reads_interrupted() -> None:
    with closing(db.connect()) as database:
        account = _google(database)
        _calendar(database, account, push=True)
        channels.save(
            channels.Channel(CHANNEL, ROUTE, CALENDAR, "res-1", "token", 5_000, account.id, 1)
        )

        assert _health(database, "Calendar", 4_000)[0] == "monitoring"
        state, reason = _health(database, "Calendar", 5_001)
    assert state == "interrupted" and "stopped telling Atlas about changes to Calendar" in reason


def test_a_calendar_with_no_notices_set_up_says_it_is_read_only_at_start() -> None:
    with closing(db.connect()) as database:
        account = _google(database)
        _calendar(database, account, push=False)

        state, reason = _health(database, "Calendar", 2_000)
    assert state == "none" and "doesn't tell Atlas of changes" in reason


def test_outlook_mail_with_nothing_set_up_to_tell_atlas_is_not_monitoring() -> None:
    with closing(db.connect()) as database:
        account = save_connection(
            database,
            provider="microsoft",
            address="rep@contoso.com",
            name="Rep",
            scopes=("Mail.ReadWrite",),
            now=0,
        )
        source_positions.save(database, account.id, "mail", "m", None, 1_000, again_at=1_500)

        state, reason = _health(database, "Outlook", 2_000)
    assert state == "none" and "doesn't tell Atlas of new mail" in reason
    assert "moment it arrives" not in reason


def test_a_failing_outlook_meeting_wake_reads_interrupted() -> None:
    with closing(db.connect()) as database:
        account = save_connection(
            database,
            provider="microsoft",
            address="rep@contoso.com",
            name="Rep",
            scopes=("Calendars.ReadWrite",),
            now=0,
        )
        graph_bindings.save(
            ROUTE,
            graph_bindings.Binding(
                account.id,
                "me/events",
                "calendar",
                "client-state-secret-long-enough-32",
                "sub-1",
                1,
                "https://atlas.example.com/events/graph/" + ROUTE,
                10_000,
            ),
        )
        source_positions.problem(
            database, account.id, "graph-wakes:" + ROUTE, "Microsoft refused the read.", 2_000
        )

        state, reason = _health(database, "Calendar", 3_000)
    assert state == "interrupted" and "Microsoft refused the read." in reason


def test_a_mac_source_with_nothing_watching_it_is_not_monitoring() -> None:
    with closing(db.connect()) as database:
        devices.seen(
            database, "mac-1", name="Mac", platform="macos", connectors=["imessage"], now=1_000
        )
        scope = device_source_bootstraps.observe(database, "mac-1", ["imessage"], changed=True)
        assert scope is not None
        device_watches.save(
            database, "mac-1", "imessage", "chat-1", scope, True, None, None, None, 1_000
        )

        health = device_source_health.describe(database, "mac-1", "imessage")
    assert health is not None and health.state != "monitoring"
