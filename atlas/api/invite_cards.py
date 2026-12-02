"""Find a time's invite under the floor: said through Compose, an invite the floor holds (more
than `floor.MANY_PEOPLE` guests) sends nothing and waits as a calendar card on Needs you, which
the user decides as any other (decision 2026-11-03, `.scratch/verification-2026-11-03/spec.md`;
`docs/adr/2026-10-29-auto-review-checks-actions-under-a-code-floor.md`). A pressed invite is the
user's click on the form that lists every guest, and goes at once (`calendar.create`)."""

from datetime import UTC

from atlas import config
from atlas.api import calendar
from atlas.api.calendar_offers import hidden_session
from atlas.api.contracts.meetings import CalendarCreateParams
from atlas.approvals import approvals
from atlas.connections.reach import Using
from atlas.store.approvals import Card, JsonObject, find_card
from atlas.time_zones import time_label
from atlas.tools.action_decision.floor import clear_of_floor


def _payload(params: CalendarCreateParams, account: str) -> JsonObject:
    """The new event as `EditCalendarEvent` proposes one."""
    return {
        "action": "create",
        "calendar_id": account,
        "event_id": None,
        "changed": ["attendees", "description", "end", "location", "start", "title"],
        "add_meet": params.conference,
        "response": None,
        "title": params.title,
        "start": params.start.isoformat(),
        "end": params.end.isoformat(),
        "attendees": list(params.attendees),
        "location": params.location,
        "description": params.agenda,
        "notify": True,
        # The zone the card's times are named in, as EditCalendarEvent names it.
        "zone": str(config.rep_timezone() or UTC),
    }


def held(params: CalendarCreateParams) -> bool:
    """Whether this invite waits on its card: said, and not clear of the floor."""
    return params.by == "spoken" and not clear_of_floor(
        "calendar.change", {"action": "create", "attendees": params.attendees}
    )


def propose(using: Using, params: CalendarCreateParams) -> Card:
    """The invite's pending card, one per request (said again, the same card). Raises ValueError
    when the calendar account isn't connected."""
    card_id = params.request_id.hex
    if (made := find_card(using.database, card_id)) is not None:
        return made
    reach = calendar.selected(using, params.connection_id)
    if reach is None:
        raise ValueError("Connect Google or Microsoft with Calendar before creating a meeting.")
    when = time_label(params.start, params.end, config.rep_timezone() or UTC)
    return approvals.propose(
        using.database,
        session_id=hidden_session(using),
        tool_call_id="calendar.create",
        reach=reach,
        kind="calendar.change",
        payload=_payload(params, reach.account),
        summary=f"Invite {', '.join(params.attendees)}: {params.title}, {when}",
        now=using.clock().timestamp(),
        card_id=card_id,
    )
