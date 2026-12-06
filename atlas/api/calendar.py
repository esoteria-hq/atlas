"""The Calendar page uses only the connected account's primary calendar and retains its meetings;
Find a time reads busy times on that same account."""

from datetime import datetime
from typing import Literal, cast

import httpx

from atlas import config
from atlas.api.contracts.meetings import (
    BusySpan,
    CalendarAccount,
    CalendarCreateParams,
    CalendarCreateResult,
    CalendarFreeBusyParams,
    CalendarFreeBusyResult,
    CalendarListParams,
    CalendarListResult,
    Meeting,
)
from atlas.api.meeting_links import conference_link
from atlas.connections import calendar
from atlas.connections.reach import NotConnected, Reach, Using, reach_by_id, reachable
from atlas.integrations import google_calendar, outlook_calendar
from atlas.integrations.calendar_types import BusyTimes, CalendarEvent, EventFields
from atlas.integrations.errors import MeetingCancelled, ProviderError
from atlas.store import briefs, calendar_creates, meetings, routines


def accounts(using: Using) -> list[Reach]:
    return [r for r in reachable(using, "calendar") if r.allows("calendar")]


def selected(using: Using, connection_id: str | None) -> Reach | None:
    if connection_id is None:
        choices = accounts(using)
        return next(
            (r for r in choices if r.connection.id == config.calendar_connection()),
            next(iter(choices), None),
        )
    reach = reach_by_id(using, connection_id)
    if reach is None or not reach.does("calendar") or not reach.allows("calendar"):
        raise ValueError("That calendar account is not connected or Calendar was not allowed.")
    return reach


def remember(using: Using, reach: Reach, event: CalendarEvent) -> Meeting:
    snapshot = {
        "title": event.title,
        "start": event.start.isoformat(),
        "end": event.end.isoformat(),
        "attendees": [a.email for a in event.attendees],
        # What the calendar calls each guest that it names, by address: Routines' suggestions name
        # a guest with no Rolodex page by it.
        "guest_names": {a.email: a.name for a in event.attendees if a.name},
        "organizer": event.organizer,
        "join_url": event.meeting_link or conference_link(event.location, event.description),
        "all_day": event.all_day,
        "location": event.location,
        "agenda": event.description,
        "declined": event.response == "declined",
        "accepted": event.response == "accepted",
    }
    saved = meetings.save_meeting(
        using.database,
        snapshot,
        connection_id=reach.connection.id,
        calendar_id="primary",
        event_id=event.event_id,
        account=meetings.calendar_account(reach.connection),
    )
    return with_recording(using, saved)


def with_recording(using: Using, snapshot: dict[str, object]) -> Meeting:
    snapshot = {**snapshot, "off_calendar": not bool(snapshot.get("connection_id"))}
    meeting = Meeting.model_validate({k: v for k, v in snapshot.items() if k != "guest_names"})
    record = meetings.latest_recording(using.database, meeting.id)
    if record:
        meeting.transcript_state = record["state"]
        meeting.unwritten = (
            "failed"
            if record["state"] == "failed"
            else "no_speech"
            if meetings.no_speech(record)
            else None
        )
    briefs.publish(using.database)
    for kind, field in (("pre", "brief"), ("post", "write_up")):
        routine = routines.find(using.database, "brief:" + kind)
        meeting.briefs_enabled |= bool(routine and routine.enabled and not routine.deleted)
        row = using.database.execute(
            (
                "SELECT b.id,b.body,t.status,t.wait_reason FROM briefs b JOIN tasks t "
                "ON t.id=b.task_id WHERE b.meeting_id=? AND b.kind=? AND b.stale=0"
                " ORDER BY b.created_at DESC,b.rowid DESC LIMIT 1"
            ),
            (meeting.id, kind),
        ).fetchone()
        if row:
            setattr(meeting, field + "_id", row[0] if row[1] else None)
            setattr(meeting, field + "_state", briefs.state(row[1], row[2], row[3]))
            meeting.briefs_enabled = True
    return meeting


async def refresh(using: Using, meeting_id: str) -> Meeting | None:
    reference = meetings.calendar_reference(using.database, meeting_id)
    if reference is None:
        return None
    connection_id, calendar_id, event_id = reference
    try:
        reach = selected(using, connection_id)
        if reach:
            return remember(using, reach, await calendar.event(reach, calendar_id, event_id))
    except (ProviderError, ValueError, httpx.RequestError):
        pass
    return None


async def of_event(using: Using, reach: Reach, event_id: str) -> Meeting | None:
    """The meeting of the calendar event `event_id` on `reach`'s primary calendar, read live and
    kept; None when that calendar has no such event. Raises ProviderError when it can't be read or
    the meeting was cancelled (`MeetingCancelled`), and httpx.RequestError when it can't be
    reached."""
    try:
        event = await calendar.event(reach, "primary", event_id)
    except ProviderError as error:
        if error.kind == "not_found" and not isinstance(error, MeetingCancelled):
            return None
        raise
    return remember(using, reach, event)


async def listing(
    using: Using, params: CalendarListParams, *, include_retained: bool = True
) -> CalendarListResult:
    choices = accounts(using)
    reach = selected(using, params.connection_id)
    listed: list[Meeting] = []
    incomplete = False
    problem = None
    if reach:
        try:
            if reach.connection.provider == "google":
                result = await reach.call(
                    lambda token: google_calendar.primary_events(
                        reach.http, token, start=params.start, end=params.end
                    )
                )
            else:
                result = await calendar.events(reach, start=params.start, end=params.end)
            listed = [remember(using, reach, e) for e in result.events]
            incomplete = result.cut
        except (ProviderError, httpx.RequestError):
            problem = "Atlas couldn't read your connected calendar. Showing saved recordings."
    seen = {m.id for m in listed}
    for snapshot in meetings.retained(using.database) if include_retained else []:
        m = with_recording(using, snapshot)
        if (
            m.id not in seen
            and m.start < params.end
            and m.end > params.start
            and (m.connection_id is None or (reach and m.connection_id == reach.connection.id))
        ):
            listed.append(m)
    return CalendarListResult(
        calendar="connected" if reach else "off",
        connection_id=reach.connection.id if reach else None,
        accounts=[
            CalendarAccount(
                id=r.connection.id,
                address=r.account,
                provider=cast(Literal["google", "microsoft"], r.connection.provider),
            )
            for r in choices
        ],
        meetings=sorted(listed, key=lambda m: m.start),
        incomplete=incomplete,
        calendar_problem=problem,
    )


async def during(using: Using, start: datetime, end: datetime) -> list[str]:
    """The selected calendar's meetings between `start` and `end` as it reads now, by id; none
    when it can't be read. Another account's copy of a meeting, and one since moved or cancelled,
    aren't among them, and a recording is kept whatever the calendar answers."""
    try:
        result = await listing(
            using, CalendarListParams(start=start, end=end), include_retained=False
        )
    except (ValueError, ProviderError, httpx.RequestError):
        return []
    return [] if result.calendar_problem else [m.id for m in result.meetings]


async def create(using: Using, params: CalendarCreateParams) -> CalendarCreateResult:
    """The form's explicit submit authorizes creating this invite and telling its guests: a press
    however many, said through Compose only as many as the floor lets go with no card (a spoken
    invite the floor holds waits on its card instead, `invite_cards`, before this is called)."""
    reach = selected(using, params.connection_id)
    if reach is None:
        raise ValueError("Connect Google or Microsoft with Calendar before creating a meeting.")
    request_id = params.request_id.hex
    # Who decided it isn't what it is: an invite said, then pressed after a failure, is one.
    event_id = calendar_creates.begin(
        using.database, request_id, reach.connection.id, params.model_dump_json(exclude={"by"})
    )
    if event_id:
        found = await calendar.event(reach, "primary", event_id)
        return CalendarCreateResult(meeting=remember(using, reach, found))
    fields = EventFields(
        title=params.title,
        start=params.start,
        end=params.end,
        attendees=params.attendees,
        location=params.location,
        description=params.agenda,
        add_meet=params.conference,
    )
    if reach.connection.provider == "google":
        event_id = await reach.call(
            lambda token: google_calendar.create(
                reach.http,
                token,
                "primary",
                fields,
                notify=bool(params.attendees),
                request_id=request_id,
            )
        )
    else:
        event_id = await reach.call(
            lambda token: outlook_calendar.create(
                reach.http, token, fields, zone=config.rep_timezone(), request_id=request_id
            )
        )
    calendar_creates.created(using.database, request_id, event_id, now=using.clock().timestamp())
    found = await calendar.event(reach, "primary", event_id)
    return CalendarCreateResult(meeting=remember(using, reach, found))


async def free_busy(using: Using, params: CalendarFreeBusyParams) -> CalendarFreeBusyResult:
    """Busy times on the account the Calendar page shows. A provider that refuses or doesn't
    answer is a problem with nothing seen, never an error, so Find a time can say so. Raises
    ValueError for an account that isn't connected with Calendar."""
    reach = selected(using, params.connection_id)
    guests = params.attendees
    if reach is None:
        times = BusyTimes(None, {}, ["No calendar is connected: connect Google or Microsoft."])
    else:
        try:
            times = await calendar.busy(reach, guests, start=params.start, end=params.end)
        except (ProviderError, NotConnected) as error:
            times = BusyTimes(None, {}, [str(error)])
        except httpx.HTTPError:
            times = BusyTimes(None, {}, ["The calendar didn't answer. Try again in a moment."])

    def shown(spans: list[tuple[datetime, datetime]] | None) -> list[BusySpan] | None:
        return None if spans is None else [BusySpan(start=a, end=b) for a, b in sorted(spans)]

    return CalendarFreeBusyResult(
        connection_id=reach.connection.id if reach else None,
        mine=shown(times.mine),
        guests={guest: shown(times.guests.get(guest)) for guest in guests},
        problems=times.problems,
        incomplete=times.mine is None or bool(times.problems),
    )
