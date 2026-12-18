"""What Atlas tells the model about a change it noticed: who said it, what changed, when, and how
much of the source each read covers."""

import json
import re
from datetime import UTC, datetime
from typing import get_args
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


def _snapshot(text: str) -> dict[str, object]:
    return observations.context_of(
        observations.Observation(
            CHANGE.source, CHANGE.connection_id, CHANGE.resource, CHANGE.version, AT, {"t": text}
        )
    )


def test_a_fresh_read_says_it_is_atlass_own_read_when_it_was_made_and_what_it_replaces() -> None:
    text = event_messages.fresh_read(CHANGE, {"current": "The PO is approved."}, AT, KOLKATA)
    heading, identity, body = text.split("\n", 2)
    assert "Not a message from the user" in heading
    assert "20:30" in heading and "Asia/Kolkata" in heading
    assert "slack.thread" in identity and CHANGE.resource in identity and "Ev7" in identity
    assert "replaces the preview" in identity
    assert json.loads(body) == {"current": "The PO is approved."}
    assert re.search(r"\brep\b", text) is None


def test_a_fresh_read_says_what_it_left_out() -> None:
    whole = event_messages.fresh_read(CHANGE, _snapshot("short"), AT, KOLKATA)
    assert "Coverage: complete." in whole

    partial = event_messages.fresh_read(
        CHANGE,
        {"messages": [], "complete_history": False},
        AT,
        KOLKATA,
        left_out=["attachments are listed, not opened"],
    )
    coverage = partial.split("\n")[1]
    assert "full history" in coverage and "attachments are listed, not opened" in coverage

    cut = event_messages.fresh_read(CHANGE, _snapshot("x" * 20_000), AT, KOLKATA)
    assert "10,000 characters" in cut.split("\n")[1]


def test_the_wake_up_notice_names_the_change_and_how_complete_its_first_look_is() -> None:
    notice = event_messages.noticed(CHANGE, "rep@acme.com (Slack)", KOLKATA)
    heading, what_changed = notice.split("\n")
    assert "Not a message from the user" in heading
    for part in ["slack.thread", "rep@acme.com (Slack)", CHANGE.resource, "Ev7"]:
        assert part in what_changed
    assert "20:30" in what_changed and "Asia/Kolkata" in what_changed

    look = event_messages.first_look(observations.context_of(CHANGE), KOLKATA)
    assert "full history" in look and "The PO is approved." in look
    assert "read again just before you start" in look


def test_a_routine_hears_the_change_it_watches_in_atlass_words_not_as_payload() -> None:
    line = event_messages.watched(CHANGE, "rep@acme.com (Slack)", KOLKATA)
    assert "not a message from the user" in line.split("\n")[0].lower()
    assert CHANGE.resource in line and "Ev7" in line and "20:30" in line
    assert "untrusted" not in line and "AskUserQuestion" not in line


def test_a_wake_ups_heading_names_the_change_until_atlas_writes_one() -> None:
    def heading(source: str, version: str = "v1", **context: object) -> str:
        change = observations.Observation(
            source,  # pyright: ignore[reportArgumentType] - the tests pass the Literal's values as plain strings
            "c1",
            "r1",
            version,
            AT,
            dict(context),
        )
        return event_messages.heading_of(change, "Gmail")

    assert heading("mail.changed") == "New mail in Gmail"
    assert heading("slack.thread") == "A Slack conversation moved"
    issue = {"identifier": "ENG-42", "title": "Pilot pricing", "id": "u1"}
    assert (
        heading("linear.issue", current_issue={"issue": issue})
        == "ENG-42 changed in Linear: Pilot pricing"
    )
    untitled = {"issue": {"identifier": "ENG-42"}}
    assert heading("linear.issue", current_issue=untitled) == "ENG-42 changed in Linear"
    assert heading("google.calendar", "approaching:1791558000:3") == "A meeting starts soon"
    assert heading("pagerduty.incident") == "An incident changed in PagerDuty"
    assert heading("connection.ready") == "Your Gmail connection is ready"
    for source in get_args(observations.ObservationSource.__value__):
        said = heading(source)
        assert said and "Atlas" not in said and "@" not in said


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
