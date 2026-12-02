"""`atlas trace why`: for each change matching what an Admin asks (an email's sender, subject
words or id; a Slack message's words; a Linear issue; a file; one kind of source), what Atlas did
with it: passed over and why, or kept as an Observation with how its row of the Wake-up inbox
ended (`wake_up_ends`) and the run to read; and, when nothing matches, what having no record means
(.scratch/proactivity-explained/spec.md, One answer for Admins)."""

import sqlite3
from collections.abc import Sequence

from atlas.store import gaps, notices, observations, passed_over, wake_up_ends
from atlas.trace_view import when

_NO_RECORD = (
    "No record of {what} like that. It never reached Atlas's readers (the app didn't tell Atlas,"
    " or the connection wasn't working), it came before these records began, or it is older"
    f" than the {passed_over.KEEP_DAYS} days they are kept.\n"
)


def why(
    database: sqlite3.Connection,
    *,
    sender: str | None = None,
    subject: str | None = None,
    message: str | None = None,
    text: str | None = None,
    issue: str | None = None,
    file: str | None = None,
    source: str | None = None,
    since: float | None = None,
    now: float,
) -> str:
    """One line per matching change, newest first, a kept one's with its row's end as of
    `now`."""
    words = subject or text
    item = message or issue or file
    asked_mail = bool(sender or subject or message) and source in (None, "mail")
    kind = "mail" if asked_mail else source
    lines: list[tuple[float, str]] = [
        (recorded.item.happened_at, passed_line(recorded.item))
        for recorded in passed_over.matching(
            database,
            author=sender,
            title=words or (file if not item else None),
            item_id=item,
            source=kind,
            since=since,
        )
    ]
    lines += kept_lines(
        database,
        observations.kept(
            database,
            sources=observations.SOURCES_OF.get(kind or "") if kind else None,
            sender=sender,
            words=words,
            item=item,
            since=since,
        ),
        now=now,
    )
    if source and not (sender or subject or message or text or issue or file):
        lines += refusal_lines(database, source, since or 0)
        lines += [
            (gap.recorded_at, gap_line(gap))
            for gap in gaps.listed(
                database, sources=_GAP_SOURCES.get(source, (source,)), since=since or 0
            )
        ]
    lines.sort(key=lambda each: -each[0])
    what = "an email" if asked_mail else "a change"
    return "".join(line for _, line in lines) or _NO_RECORD.format(what=what)


# The sources a Gap is kept under, where they differ from `--source`'s.
_GAP_SOURCES = {"teams": ("teams", "transcripts")}

# The receivers each kind of source's notices come through, for every `--source`: a Round and a
# due Next check are Atlas's own looks, so no notice of either is ever refused at a door.
_PROVIDERS_OF: dict[str, tuple[str, ...]] = {
    "mail": ("google", "microsoft"),
    "calendar": ("google", "microsoft"),
    "drive": ("google", "microsoft"),
    "teams": ("microsoft",),
    "slack": ("slack",),
    "linear": ("linear",),
    "webhook": ("webhook",),
    "round": (),
    "check": (),
}


def refusal_lines(
    database: sqlite3.Connection, source: str | None, since: float
) -> list[tuple[float, str]]:
    """The source's receivers' refusals (every receiver's, with None) in the last 7 days, one line
    a provider and reason."""
    grouped: dict[tuple[str, str], list[notices.Rejected]] = {}
    providers = _PROVIDERS_OF[source] if source else None
    if providers == ():
        return []
    for refusal in notices.rejected(database, providers=providers, since=since):
        grouped.setdefault((refusal.provider, refusal.reason), []).append(refusal)
    lines: list[tuple[float, str]] = []
    for (provider, reason), each in grouped.items():
        latest = each[0]
        detail = f" ({latest.detail})" if latest.detail else ""
        lines.append(
            (
                latest.received_at,
                f"{when(latest.received_at)}  {len(each)} {provider} notice(s) refused at the door:"
                f" {reason}{detail}, the last answered {latest.status}\n",
            )
        )
    return lines


def gap_line(gap: gaps.Gap) -> str:
    return (
        f"{when(gap.recorded_at)}  a Gap of {gap.provider} {gap.source} {gap.resource}"
        f" from {when(gap.from_at)} to {when(gap.to_at)}: {gap.cause}; recovered: {gap.recovered}\n"
    )


def passed_line(item: passed_over.PassedOver) -> str:
    named = _named(item.title or item.container or item.item_id, item.author)
    return (
        f"{when(item.happened_at)}  passed over: {passed_over.SAID[item.reason]}"
        f"  {named} ({item.provider} {item.source})\n"
    )


def kept_lines(
    database: sqlite3.Connection, kept: Sequence[observations.KeptMail], *, now: float
) -> list[tuple[float, str]]:
    """Each kept change's line with how its row ended (`wake_up_ends`), by when it came."""
    ends = wake_up_ends.of(database, [each.id for each in kept], now=now)
    return [(each.received_at, kept_line(each, ends[each.id])) for each in kept if each.id in ends]


def kept_line(kept: observations.KeptMail, end: wake_up_ends.End) -> str:
    seen = f"{when(kept.received_at)}  kept: {_named(kept.subject or kept.resource, kept.sender)}"
    since = f" since {when(end.since)}" if end.since else ""
    work = f" (run {end.run_id})" if end.run_id else f" (task {end.task_id})" if end.task_id else ""
    return f"{seen}  {end.said}{since}{work}\n"


def _named(title: str, author: str) -> str:
    said = title or "(no subject)"
    return f"{said} from {author}" if author else said
