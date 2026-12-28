"""What Atlas tells the model about a change it noticed: who said it, what changed, when, and how
much of the source each read covers."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from atlas.proactive import event_messages
from atlas.store import observations

KOLKATA = ZoneInfo("Asia/Kolkata")
AT = datetime(2026, 10, 9, 15, 0, tzinfo=UTC).timestamp()
CHANGE = observations.Observation(
    "slack.thread",
    "slack-1",
    "C0DEAL:1791558000.000100",
    "Ev7",
    AT,
    {"current_thread": ["The PO is approved."], "complete_history": False},
)


def test_an_all_day_events_day_is_named_with_its_weekday_and_a_non_event_says_nothing() -> None:
    all_day: dict[str, object] = {
        "current_resource": {"start": {"date": "2026-11-21"}, "end": {"date": "2026-11-22"}}
    }
    said = event_messages.event_times(all_day, KOLKATA)
    assert "Saturday, November 21, 2026 (all day)" in said
    assert "Sunday" not in said
    assert event_messages.event_times({"current_thread": ["The PO is approved."]}, KOLKATA) == ""


def test_an_outlook_events_utc_times_are_named_on_the_users_clock_with_their_weekdays() -> None:
    # Graph's times as Atlas asks for them: in UTC, with no offset.
    outlook: dict[str, object] = {
        "current_event": {
            "start": {"dateTime": "2026-11-21T16:00:00.0000000", "timeZone": "UTC"},
            "end": {"dateTime": "2026-11-21T20:00:00.0000000", "timeZone": "UTC"},
        }
    }
    said = event_messages.event_times(outlook, KOLKATA)
    assert "starts Saturday, November 21, 2026, 21:30" in said
    assert "ends Sunday, November 22, 2026, 01:30" in said


def test_account_notes_recent_connection_time_and_omits_older_ones() -> None:
    from contextlib import closing

    from atlas.store import connections, db

    with closing(db.connect()) as database:
        saved = connections.save_connection(
            database,
            provider="google",
            address="vivek@acme.com",
            name="Vivek",
            scopes=(),
            now=AT,
        )
        recent = event_messages.account(database, saved.id, now=AT + 300.0, zone=KOLKATA)
        assert "vivek@acme.com (Google)" in recent
        assert f"connection_id {saved.id}" in recent
        assert "connected Friday, October 09, 2026, 20:30" in recent
        assert "Asia/Kolkata" in recent

        older = event_messages.account(database, saved.id, now=AT + 90_000.0, zone=KOLKATA)
        assert older == f"vivek@acme.com (Google), connection_id {saved.id}"

        observations.receive(
            database,
            observations.Observation("mail.changed", saved.id, "m1", "m1", AT + 120.0, {}),
            AT + 120.0,
        )
        inferred_recent = event_messages.account(database, saved.id, zone=KOLKATA)
        assert "connected Friday, October 09, 2026, 20:30" in inferred_recent

        observations.receive(
            database,
            observations.Observation("mail.changed", saved.id, "m2", "m2", AT + 90_000.0, {}),
            AT + 90_000.0,
        )
        inferred_older = event_messages.account(database, saved.id, zone=KOLKATA)
        assert inferred_older == f"vivek@acme.com (Google), connection_id {saved.id}"
