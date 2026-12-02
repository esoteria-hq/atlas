"""What the model reads with each of the user's messages: the session's start date, each message's
[Now: …] (with the time on the user's calendar when it is set to another zone), the accounts
connected when it was sent and what became of the cards the user decided since their last
message."""

import sqlite3
from collections.abc import Sequence
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from atlas.store.connections import PROVIDER_NAMES, Connection, list_connections
from atlas.time_zones import same_clock

_UNKNOWN_ZONE = "UTC; the user's timezone is unknown"


# After the session's start date: where each message's own time is.
CURRENT_TIME = "The current date and time are on the [Now: …] line of each message."


def conversation_started(started_at: datetime, zone: ZoneInfo | None) -> str:
    """The system prompt's date line: the day the session started on the rep's calendar."""
    local, label = _on_rep_clock(started_at, zone)
    return f"Conversation started: {local:%A, %B %d, %Y} ({label})"


def started_line(started_at: datetime, zone: ZoneInfo | None) -> str:
    """The day the session started, then where each message's own time is: the last line of the
    Time section, or the prompt's date line where it has none."""
    return f"{conversation_started(started_at, zone)}. {CURRENT_TIME}"


def api_content(
    text: str,
    *,
    now: datetime,
    zone: ZoneInfo | None,
    connected: Sequence[str] = (),
    outcomes: Sequence[str] = (),
    calendar_zone: ZoneInfo | None = None,
) -> str:
    """The user's text as sent to the model: then a blank line, the [Now: …] line (with the time on
    the user's calendar when it is set to another zone: `beside_calendar`) and, when there are
    any, a [Connected when sent: …] line naming each connected account (`address (Provider)`,
    `address (Slack, Workspace)`, with `needs reconnecting` when it does) and a [Cards decided
    since the user's last message: …] line saying what became of each (`approval_outcomes`).

    Saved as the message's `api_content`, so every later run resends what was true when it was
    sent.
    """
    lines = [
        f"{text}\n\n[Now: {on_rep_clock(now, zone)}{beside_calendar(now, zone, calendar_zone)}]"
    ]
    if connected:
        lines.append(f"[Connected when sent: {', '.join(connected)}]")
    if outcomes:
        lines.append(decided_line(outcomes))
    return "\n".join(lines)


def decided_line(outcomes: Sequence[str]) -> str:
    """What became of the cards the user decided, as the model is told it once: with the user's
    next message, or written into the conversation as the run reads it next."""
    return f"[Cards decided since the user's last message: {'; '.join(outcomes)}]"


def on_rep_clock(moment: datetime, zone: ZoneInfo | None) -> str:
    """A moment as the [Now: …] line says it: weekday, date and time in the rep's zone, then the
    zone named."""
    local, label = _on_rep_clock(moment, zone)
    return f"{local:%A, %B %d, %Y, %H:%M} ({label})"


def beside_calendar(moment: datetime, zone: ZoneInfo | None, calendar_zone: ZoneInfo | None) -> str:
    """What the [Now: …] line adds when the user's calendar is set to a zone keeping another clock
    than the user's (their computer's): the calendar's zone and the time there, so Atlas can tell
    which zone a time it reads or is told means, or ask; "" otherwise. Atlas's clock stays the
    user's (docs/adr/2026-10-12-the-reps-clock-follows-their-computer.md)."""
    if calendar_zone is None or zone is None or same_clock(zone, calendar_zone, moment):
        return ""
    there, label = _on_rep_clock(moment, calendar_zone)
    return (
        f"; the user's calendar is set to another zone, where it is"
        f" {there:%A, %B %d, %Y, %H:%M} ({label})"
    )


def on_rep_clock_at(at: float, zone: ZoneInfo | None) -> str:
    """A recorded time, in seconds, as `on_rep_clock` says it."""
    return on_rep_clock(datetime.fromtimestamp(at, UTC), zone)


def stamp(at: float, zone: ZoneInfo | None) -> str:
    """A recorded time, in seconds, as a short ISO 8601 stamp on the rep's clock (UTC while the
    zone is unknown)."""
    return datetime.fromtimestamp(at, zone or UTC).isoformat(timespec="minutes")


def connected_now(database: sqlite3.Connection) -> list[str]:
    """Every connection as the [Connected: …] line names it (`connected_label`)."""
    return [connected_label(each) for each in list_connections(database)]


def connected_label(connection: Connection) -> str:
    """One connection as the [Connected: …] line names it: `address (Provider)`, with a Slack
    connection's workspace (`address (Slack, Acme)`) and whether it needs reconnecting; a custom
    connection, which has no address, by the name the user gave it."""
    about = [PROVIDER_NAMES.get(connection.provider, connection.provider)]
    if connection.workspace:
        about.append(connection.workspace.name)
    if connection.state == "needs_reconnect":
        about.append("needs reconnecting")
    who = connection.app_name if connection.custom else connection.address
    return f"{who} ({', '.join(about)})"


def _on_rep_clock(moment: datetime, zone: ZoneInfo | None) -> tuple[datetime, str]:
    """The moment in the rep's zone, and the zone named as Hermes does: IANA name,
    abbreviation and UTC offset. UTC, said to be a stand-in, while the zone is unknown."""
    if zone is None:
        return moment.astimezone(UTC), _UNKNOWN_ZONE
    local = moment.astimezone(zone)
    abbreviation, offset = local.strftime("%Z"), local.strftime("%z")
    names = [zone.key] if abbreviation == zone.key else [zone.key, abbreviation]
    return local, ", ".join([*names, f"UTC{offset[:3]}:{offset[3:]}"])
