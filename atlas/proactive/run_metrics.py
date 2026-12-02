"""Run counts for the server's alarms: after each look, a profile's worker tells the CloudWatch
agent on the server, as StatsD over UDP, how many runs ended since it last did, how many of them
were failing, what every model call since cost, how many of the profile's newest runs in a
row are failing, how far its copies to Langfuse are behind (the oldest waiting copy's age and how
many Langfuse refused) and how many copies a send whose answer was lost left maybe missing, how
many notices each provider's receiver refused, how long each
provider the profile is connected to has been silent, how many Gaps a reader couldn't fully
recover, and how many of its Google readers Atlas hasn't read for an hour
(`store.unread_sources`). The alarms (`infra/server/README.md`) read
them across every profile.

A run is failing when it ended failed or crashed, raised a model error or got a thumbs-down. A
tool error the model recovered from is not: the alarms email the developer only when something
is really wrong, and `atlas trace list --failed` still lists such runs.

No AWS library, no credentials: a profile only sends lines to the agent on its own machine. A line
that can't be sent is dropped; the next look sends the next."""

import contextlib
import socket
import sqlite3
from collections.abc import Awaitable, Callable

from atlas import config
from atlas.connections.reach import Using
from atlas.proactive.jobs import Counts
from atlas.store import connections, gaps, notices, run_marks, trace_outbox, unread_sources

# The CloudWatch agent's StatsD listener on the server (its `statsd` section).
AGENT = ("127.0.0.1", 8125)
# How many of the newest runs `failing_in_a_row` looks back over.
_NEWEST = 10

type Send = Callable[[str], None]


def publisher(send: Send | None = None) -> Callable[[Using], Awaitable[Counts]]:
    """What the worker publishes after each look, through `send` (by default UDP to the agent).
    Each counts from the end of the window before, starting when the worker does."""
    since: list[float] = []

    async def publish(using: Using) -> Counts:
        now = using.clock().timestamp()
        start = since[0] if since else now
        lines = said(using.database, config.profile_name(), since=start, until=now)
        for line in lines:
            (send or _udp)(line)
        since[:] = [now]
        return {"lines": len(lines)}

    return publish


def said(database: sqlite3.Connection, profile: str, *, since: float, until: float) -> list[str]:
    """The StatsD lines for the runs that ended in [since, until), tagged with the profile."""
    (ended,) = database.execute(
        "SELECT count(*) FROM runs WHERE ended_at >= ? AND ended_at < ?", (since, until)
    ).fetchone()
    # Every model call's spend: a run's, a side call's beside it, a job's, a crashed run's; and
    # every other paid call traced with them (a picture, a voice memo's speech: `paid_calls`).
    (cost,) = database.execute(
        "SELECT coalesce(sum(cost_usd), 0) FROM trace_calls WHERE ended_at >= ? AND ended_at < ?",
        (since, until),
    ).fetchone()
    # A run started before the window may end in it: failing ones are looked for from an hour back.
    failing_ended = sum(
        1
        for run in run_marks.failing(
            database, since=since - 3600, limit=10_000, tool_failures=False
        )
        if run.ended_at is not None and since <= run.ended_at < until
    )
    outbox = trace_outbox.health(database)
    maybe_missing = trace_outbox.maybe_missing(database, since=since, until=until)
    refused = notices.refused_counts(database, since=since, until=until)
    waited = round(until - outbox.oldest_waiting) if outbox.oldest_waiting is not None else 0
    tag = f"#profile:{profile}"
    return [
        f"atlas.runs_ended:{ended}|c|{tag}",
        f"atlas.runs_failing:{failing_ended}|c|{tag}",
        f"atlas.spend_cents:{round(cost * 100)}|c|{tag}",
        f"atlas.failing_in_a_row:{failing_in_a_row(database)}|g|{tag}",
        f"atlas.langfuse_oldest_waiting_seconds:{max(waited, 0)}|g|{tag}",
        f"atlas.langfuse_refused:{outbox.refused}|g|{tag}",
        f"atlas.langfuse_maybe_missing:{maybe_missing}|c|{tag}",
        f"atlas.gaps_unrecovered:{gaps.unrecovered(database, since=since, until=until)}|c|{tag}",
        f"atlas.sources_unread:{unread_sources.count(database)}|g|{tag}",
        *(
            f"atlas.notices_refused.{provider}:{refused.get(provider, 0)}|c|{tag}"
            for provider in _NOTICE_PROVIDERS
        ),
        *(
            f"atlas.notice_silence_seconds.{provider}:{silent}|g|{tag}"
            for provider, silent in _silences(database, until).items()
        ),
    ]


# The receivers whose refusals are counted, and the provider of each connection that tells Atlas
# of changes, by the name its receiver's notices go by.
_NOTICE_PROVIDERS = ("google", "microsoft", "slack", "linear", "webhook")
_TELLS_ATLAS = {"google": "gmail", "microsoft": "microsoft", "slack": "slack", "linear": "linear"}


def _silences(database: sqlite3.Connection, now: float) -> dict[str, int]:
    """Seconds since each provider the profile is connected to last had a notice taken, counted
    from when it was connected when it never has."""
    last = notices.last_taken(database)
    silent: dict[str, int] = {}
    for account in connections.list_connections(database):
        provider = _TELLS_ATLAS.get(account.provider)
        if provider is None or account.state != "connected":
            continue
        since = last.get(provider, account.connected_at)
        silent[provider] = min(silent.get(provider, 1 << 40), max(0, round(now - since)))
    return silent


def failing_in_a_row(database: sqlite3.Connection) -> int:
    """How many of the profile's newest ended runs, newest first, are failing before one isn't;
    a run whose only trouble was a tool error isn't."""
    newest = [
        run_id
        for (run_id,) in database.execute(
            "SELECT id FROM runs WHERE ended_at IS NOT NULL ORDER BY ended_at DESC, rowid DESC"
            " LIMIT ?",
            (_NEWEST,),
        )
    ]
    failing = {
        run.id
        for run in run_marks.failing(database, limit=10_000, tool_failures=False)
        if run.id in newest
    }
    streak = 0
    for run_id in newest:
        if run_id not in failing:
            break
        streak += 1
    return streak


def _udp(line: str) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp, contextlib.suppress(OSError):
        udp.sendto(line.encode(), AGENT)
