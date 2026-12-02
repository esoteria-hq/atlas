"""`atlas trace list` with `--failed`, `--until`, `--session` or `--grep`: the runs a search finds
(`store.run_search`) in every profile read, and with `--jobs` the job runs and side calls in its
window holding the words searched for. A window or a session reads as a story, so it lists oldest
first."""

import argparse

from atlas import trace_profiles, trace_view
from atlas.store import run_marks, run_search, traces

# Job runs and side calls are few beside runs; a window reads all of them it holds.
_EVERY = 10_000


class Unknown(Exception):
    """A session id that names no session's runs, or more than one session."""


def found(
    args: argparse.Namespace,
    profiles: list[trace_profiles.Profile],
    *,
    since: float | None,
    until: float | None,
) -> str:
    """The matching runs, at most `--limit`, one line each as `list` prints a run, then a line
    when more match. With `--since` (or a session and no `--until`) the earliest from then;
    otherwise the latest. Raises Unknown or ValueError for a session id it can't settle, and
    ValueError for `--jobs` with `--session` or `--failed`, which job runs and side calls lack."""
    if args.jobs and (args.session or args.failed):
        raise ValueError(
            "--session and --failed find runs, not job runs or side calls; leave out --jobs"
        )
    session = _session(args.session, profiles) if args.session else None
    search = run_search.Search(
        trigger=args.trigger,
        toolset=args.toolset,
        since=since,
        until=until,
        session_id=session,
        words=args.grep,
        failing=args.failed,
    )
    oldest_first = args.failed or until is not None or session is not None
    from_start = oldest_first and (since is not None or until is None)
    lines = [
        (
            run.started_at,
            trace_profiles.named(
                profile, trace_view.run_line(run, run_marks.marks_of(profile.database, run.id))
            ),
        )
        for profile in profiles
        for run in run_search.found(
            profile.database, search, limit=args.limit + 1, from_start=from_start
        )
    ]
    if args.jobs:
        lines += jobs(profiles, since=since, until=until, words=args.grep)
    lines.sort(key=lambda each: each[0], reverse=not from_start)
    shown = sorted(lines[: args.limit], key=lambda each: each[0], reverse=not oldest_first)
    said = "".join(line for _, line in shown)
    if not said:
        said = "No failing runs.\n" if args.failed else "No runs found.\n"
    if len(lines) > args.limit:
        later = "--since later" if from_start else "--until earlier"
        said += f"More not shown: --limit, or {later}.\n"
    return said


def _session(prefix: str, profiles: list[trace_profiles.Profile]) -> str:
    """The one session `prefix` names in the profiles: its whole id, or 8 or more of its first
    characters."""
    ids = sorted(
        {
            each
            for profile in profiles
            for each in run_search.sessions_starting(profile.database, prefix)
        }
    )
    if prefix in ids:
        return prefix
    if len(prefix) < run_search.SHORTEST_SESSION_PREFIX:
        raise ValueError(
            f"give at least {run_search.SHORTEST_SESSION_PREFIX} characters of the session's id"
        )
    if not ids:
        raise Unknown(f"no session {prefix}")
    if len(ids) > 1:
        raise Unknown(f"session {prefix} is ambiguous: {', '.join(ids)}")
    return ids[0]


def jobs(
    profiles: list[trace_profiles.Profile],
    *,
    since: float | None,
    until: float | None,
    words: str | None = None,
    limit: int = _EVERY,
) -> list[tuple[float, str]]:
    """Of the newest `limit` job runs that made model calls and side calls made outside any run,
    those started from `since` and before `until`, holding `words` when given, each with when it
    started."""

    def within(at: float) -> bool:
        return (since or 0) <= at < (until or float("inf"))

    listed: list[tuple[float, str]] = []
    for profile in profiles:
        held = (
            (
                run_search.jobs_holding(profile.database, words),
                run_search.side_calls_holding(profile.database, words),
            )
            if words
            else None
        )
        listed += [
            (job.started_at, trace_profiles.named(profile, trace_view.job_line(job)))
            for job in traces.jobs_with_calls(profile.database, limit=limit)
            if within(job.started_at) and (held is None or job.job_run_id in held[0])
        ]
        listed += [
            (call.started_at, trace_profiles.named(profile, trace_view.side_line(call)))
            for call in traces.side_calls(profile.database, limit=limit)
            if within(call.started_at) and (held is None or call.id in held[1])
        ]
    return listed
