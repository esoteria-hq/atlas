"""`atlas trace`: an Admin's reading of runs and their Traces on the server: this profile's, one
user's or every user's (`trace_profiles`), as a list, one Trace, a timeline or an export; the
Cards log of what Atlas brought on its own (`cards`); and its misses as noise-eval cases
(`misses`)."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from atlas import config, paths, trace_listing, trace_profiles, trace_view
from atlas.store import (
    cards_log,
    cards_log_view,
    observations,
    run_marks,
    runs,
    trace_outbox,
    traces,
)

if TYPE_CHECKING:
    from atlas.linear_event_setup import CommandParsers


def add_command(commands: CommandParsers) -> None:
    trace = commands.add_parser("trace", help="runs and what each did (Admins)")
    actions = trace.add_subparsers(dest="action", required=True)
    listing = _reading(actions.add_parser("list", help="the newest runs, newest first"))
    listing.add_argument("--all", action="store_true", help="every rep's runs on the server")
    listing.add_argument(
        "--limit", type=_at_least_one, default=50, help="at most this many, 1 or more"
    )
    listing.add_argument("--trigger", choices=("chat", "compose", "job", "event", "round"))
    listing.add_argument(
        "--toolset",
        help="runs of one toolset: proactive (Open item checks), routine (the user's routines),"
        " wake_up, round, chat, child (Subagents), …",
    )
    listing.add_argument(
        "--failed",
        action="store_true",
        help="runs that failed, crashed, had a model or tool fail, or got a thumbs-down;"
        " oldest first",
    )
    listing.add_argument(
        "--since",
        help="24h, 7d, or a date or time such as 2026-10-09T15:30, UTC unless an offset is"
        " written, such as 2026-11-10T16:00+02:00",
    )
    listing.add_argument(
        "--until",
        help="runs started before then, as --since takes it (UTC unless an offset is written,"
        " such as 2026-11-10T16:00+02:00); lists oldest first",
    )
    listing.add_argument(
        "--session",
        help="one session's runs, oldest first: its id, or at least its first 8 characters",
    )
    listing.add_argument(
        "--grep",
        help="runs whose Trace holds these words: what the user wrote during the run, what the"
        " model answered and called, tool calls' arguments and results; with --jobs, job runs'"
        " and side calls' too. Any letter's case matches; faster with --since and --until",
    )
    listing.add_argument(
        "--jobs",
        action="store_true",
        help="also the job runs that made model calls, and the side calls made outside any run",
    )
    size = _reading(actions.add_parser("size", help="how much the Traces hold, and their disk use"))
    size.add_argument("--all", action="store_true", help="every rep's on the server")
    outbox = _reading(
        actions.add_parser("outbox", help="what Langfuse refused: list, retry or discard it")
    )
    outbox.add_argument("do", choices=("list", "retry", "discard"))
    outbox.add_argument("--id", type=int, help="one refused item, as `outbox list` prints it")
    show = _reading(actions.add_parser("show", help="one run's Trace: every model call as sent"))
    show.add_argument(
        "run",
        help="the run's id as `atlas trace list` prints it, job:<id> for a job run's, or side:<id>"
        " for a side call's",
    )
    timeline = _reading(
        actions.add_parser("timeline", help="a rep's runs, job runs and cards in time order")
    )
    timeline.add_argument(
        "--since",
        help="as list takes it, UTC unless an offset is written, such as 2026-11-10T16:00+02:00;"
        " by default 24h before --until or now",
    )
    timeline.add_argument(
        "--until",
        help="leave out what came from then on, as --since takes it (UTC unless an offset is"
        " written, such as 2026-11-10T16:00+02:00)",
    )
    export = _reading(actions.add_parser("export", help="one run's Trace as JSON"))
    export.add_argument("run")
    why = _reading(
        actions.add_parser(
            "why", help="what Atlas did with a change: passed over, or how its row ended"
        )
    )
    why.add_argument("--from", dest="sender", help="words of an email's sender's address")
    why.add_argument("--subject", help="words of an email's subject")
    why.add_argument("--message", help="an email's id in the mailbox")
    why.add_argument("--text", help="words of a Slack message or other change")
    why.add_argument("--issue", help="a Linear issue's id")
    why.add_argument("--file", help="a file's id or words of its name")
    why.add_argument("--source", choices=tuple(observations.SOURCES_OF))
    why.add_argument("--since", help="24h, 7d, or a UTC date or time such as 2026-10-09T15:30")
    day = _reading(
        actions.add_parser(
            "proactive", help="a rep's proactivity in time order: notices, changes, Rounds, runs"
        )
    )
    day.add_argument("--since", default="24h")
    day.add_argument("--source", choices=tuple(observations.SOURCES_OF))
    _cards_parser(actions.add_parser("cards", help="the Cards log: what became of Atlas's cards"))
    _misses_parser(actions.add_parser("misses", help=_MISSES))
    save = _reading(
        actions.add_parser("save", help="save a run in a test set in Langfuse, to Rerun later")
    )
    save.add_argument("run")
    save.add_argument("--set", required=True, dest="test_set", help="the test set's name")


def _cards_parser(cards: argparse.ArgumentParser) -> None:
    _reading(cards).add_argument(
        "--days", type=_at_least_one, default=7, help="the last this many days, 1 or more"
    )


_MISSES = (
    "changes the Decision model left asleep that the user then handled, as noise-eval cases to"
    " scrub and add by hand"
)


def _misses_parser(misses: argparse.ArgumentParser) -> None:
    _reading(misses).add_argument(
        "--days", type=_at_least_one, default=28, help="the last this many days, 1 or more"
    )
    misses.add_argument(
        "--out",
        type=Path,
        help="the file to write; by default under this Atlas home's misses/, outside the repo",
    )


def _reading(parser: argparse.ArgumentParser) -> argparse.ArgumentParser:
    parser.add_argument("--rep", help="this rep's profile on the server, not this profile")
    parser.add_argument("--profiles-root", type=Path, default=paths.PROFILE_HOMES)
    return parser


def run_command(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    trace_profiles.server_keys()
    if args.action == "misses" and args.out and args.out.resolve().is_relative_to(_EVALS):
        parser.exit(
            2,
            "atlas trace misses: write it outside the repo's evals/: a case holds the user's own"
            " words, so scrub it and add it to evals/noise/gate_cases.json by hand\n",
        )
    if args.action == "save":
        _save(args, parser)
        return
    try:
        with trace_profiles.opened(
            rep=args.rep,
            every=getattr(args, "all", False),
            root=args.profiles_root,
            writable=args.action == "outbox" and args.do != "list",
        ) as profiles:
            sys.stdout.write(_said(args, profiles, parser))
    except trace_profiles.NoProfile as missing:
        parser.exit(1, f"atlas trace: no profile {missing}\n")
    except trace_listing.Unknown as unknown:
        parser.exit(1, f"atlas trace: {unknown}\n")
    except ValueError as unreadable:
        parser.exit(2, f"atlas trace: {unreadable}\n")


def _said(
    args: argparse.Namespace,
    profiles: list[trace_profiles.Profile],
    parser: argparse.ArgumentParser,
) -> str:
    now = datetime.now(UTC)  # noqa: TID251 - a developer command, stamped with real time
    since = trace_profiles.since(args.since, now=now) if getattr(args, "since", None) else None
    until = trace_profiles.since(args.until, now=now) if getattr(args, "until", None) else None
    if since is not None and until is not None and until <= since:
        raise ValueError("--until must be after --since")
    match args.action:
        case "show":
            return _shown(profiles[0].database, args.run, parser)
        case "export":
            return _exported(profiles[0].database, args.run, parser)
        case "size":
            return "".join(
                _named(
                    profile,
                    trace_view.size_line(
                        traces.size(profile.database), trace_outbox.health(profile.database)
                    ),
                )
                for profile in profiles
            )
        case "timeline":
            from atlas import trace_timeline

            if since is None:
                since = (until or now.timestamp()) - 24 * 3600
            return trace_timeline.timeline(profiles[0].database, since=since, until=until)
        case "proactive":
            from atlas import trace_proactive

            return trace_proactive.proactive(
                profiles[0].database,
                since=since or 0,
                until=now.timestamp() + 1,
                source=args.source,
            )
        case "cards":
            return _cards(profiles[0], days=args.days, now=now.timestamp())
        case "misses":
            return _misses(profiles[0], args, now=now)
        case "why":
            from atlas import trace_why

            asked = (args.sender, args.subject, args.message, args.text, args.issue, args.file)
            if not (any(asked) or args.source):
                parser.exit(
                    2,
                    "atlas trace why: give --from, --subject, --message, --text, --issue, --file"
                    " or --source\n",
                )
            return trace_why.why(
                profiles[0].database,
                sender=args.sender,
                subject=args.subject,
                message=args.message,
                text=args.text,
                issue=args.issue,
                file=args.file,
                source=args.source,
                since=since,
                now=now.timestamp(),
            )
        case "outbox":
            return _outbox(profiles[0].database, args.do, args.id, now=now.timestamp())
        case _:
            if args.failed or until is not None or args.session or args.grep:
                return trace_listing.found(args, profiles, since=since, until=until)
            return _listed(args, profiles, since)


def _listed(
    args: argparse.Namespace, profiles: list[trace_profiles.Profile], since: float | None
) -> str:
    listed = [
        (run.started_at, _named(profile, trace_view.run_line(run, marks(profile, run))))
        for profile in profiles
        for run in runs.recent(
            profile.database,
            limit=args.limit,
            trigger=args.trigger,
            toolset=args.toolset,
            since=since,
        )
    ]
    if args.jobs:
        listed += trace_listing.jobs(profiles, since=since, until=None, limit=args.limit)
    listed.sort(key=lambda each: -each[0])
    return "".join(line for _, line in listed[: args.limit]) or "No runs yet.\n"


def _cards(profile: trace_profiles.Profile, *, days: int, now: float) -> str:
    """The profile's Cards log over the last `days` days, in its user's time zone (UTC for
    another profile's, as the rest of `atlas trace` reads)."""
    zone = (None if profile.other else config.rep_timezone()) or UTC
    lines = cards_log.lines(profile.database, now - days * cards_log.DAY, now + 1)
    head = f"# Cards log: the last {cards_log_view.days(days)}, times in {zone}\n\n"
    return head + cards_log_view.render(lines, cards_log.numbers(lines, days=days), zone)


# The noise eval's cases live here; a file of a user's misses never does until it is scrubbed.
_EVALS = Path(__file__).resolve().parents[1] / "evals"


def _misses(profile: trace_profiles.Profile, args: argparse.Namespace, *, now: datetime) -> str:
    """The profile's misses over the last `--days` days, written as noise-eval cases to `--out`;
    nothing is written when there is none. trace_misses reads the Decision model's words, which
    load the engine's tools, so only this command loads it."""
    from atlas import trace_misses

    zone = (None if profile.other else config.rep_timezone()) or UTC
    home = paths.profile_atlas_home(profile.name, args.profiles_root) if profile.other else None
    at = now.timestamp()
    found = trace_misses.misses(
        profile.database,
        since=at - args.days * cards_log.DAY,
        until=at + 1,
        memories=paths.memories_dir(home),
    )
    if not found.cases and not found.review:
        return f"No misses in the last {args.days} days.\n"
    out = args.out or trace_misses.default_out(paths.atlas_home(), now)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(found.file() + "\n", encoding="utf-8")
    return trace_misses.said(found, out, days=args.days, zone=zone)


def _at_least_one(text: str) -> int:
    """A `--limit`: a whole number, 1 or more."""
    try:
        limit = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"give a whole number, not {text}") from None
    if limit < 1:
        raise argparse.ArgumentTypeError(f"give 1 or more, not {text}")
    return limit


def _outbox(database: sqlite3.Connection, do: str, item: int | None, *, now: float) -> str:
    match do:
        case "retry":
            count = trace_outbox.retry(database, item, now=now)
            return f"{count} refused item(s) go again at the next copy.\n"
        case "discard":
            return f"{trace_outbox.discard(database, item)} refused item(s) discarded.\n"
        case _:
            listed = [
                trace_view.refused_line(refused)
                for refused in trace_outbox.refused(database)
                if item is None or refused.id == item
            ]
            return "".join(listed) or "Langfuse has refused nothing.\n"


def marks(profile: trace_profiles.Profile, run: runs.Run) -> dict[str, float]:
    return run_marks.marks_of(profile.database, run.id)


def _named(profile: trace_profiles.Profile, line: str) -> str:
    return trace_profiles.named(profile, line)


def _shown(database: sqlite3.Connection, which: str, parser: argparse.ArgumentParser) -> str:
    if which.startswith("job:") and which[4:].isdigit():
        found = traces.jobs_with_calls(database, job_run_id=int(which[4:]))
        if found:
            return trace_view.shown_job(database, found[0])
    elif which.startswith("side:"):
        found_calls = traces.side_calls(database, call_id=which[5:])
        if found_calls:
            return trace_view.shown_side(database, found_calls[0])
    else:
        run = runs.find(database, which)
        if run is not None:
            return trace_view.shown(database, run)
    parser.exit(1, f"atlas trace show: no run {which}\n")


def _save(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    import asyncio

    import httpx

    from atlas import rerun_run, trace_sets
    from atlas.integrations.langfuse import Langfuse, LangfuseUnavailable

    settings = trace_profiles.langfuse(args.rep, root=args.profiles_root)
    if settings is None:
        parser.exit(1, "atlas trace save: no Langfuse is configured for the profile\n")

    async def save(database: sqlite3.Connection, profile: str) -> None:
        async with httpx.AsyncClient(timeout=30) as http:
            await trace_sets.save(
                Langfuse(settings, http),
                database,
                args.run,
                test_set=args.test_set,
                profile=profile,
            )

    try:
        with trace_profiles.opened(
            rep=args.rep, every=False, root=args.profiles_root, writable=True
        ) as found:
            asyncio.run(save(found[0].database, found[0].name))
    except trace_profiles.NoProfile as missing:
        parser.exit(1, f"atlas trace: no profile {missing}\n")
    except (rerun_run.NotRerunnable, LangfuseUnavailable) as refused:
        parser.exit(1, f"atlas trace save: {refused}\n")
    sys.stdout.write(f"Saved run {args.run} in test set {args.test_set}.\n")


def _exported(database: sqlite3.Connection, run_id: str, parser: argparse.ArgumentParser) -> str:
    run = runs.find(database, run_id)
    if run is None:
        parser.exit(1, f"atlas trace export: no run {run_id}\n")
    return json.dumps(trace_view.exported(database, run), indent=2, ensure_ascii=False) + "\n"
