"""`atlas trace misses`: a profile's misses (the Cards log's `missed` lines) as noise-eval cases
for the developers (.scratch/proactivity-lessons/spec.md, ticket 8). A change the Decision model
left asleep that the user then handled themselves becomes a case in `evals/noise/gate.py`'s own
format, labelled `wake`, rebuilt from what the Decision model was given: the change's words and
marks while the store still keeps them (three days, as long as it may turn out a miss), the open
items as their history kept them then, the profile's rules and standing checks as they are now,
and the scores it gave. A Wake-up that
ended with no card is Atlas's judgment, not the Decision model's: it is listed for review, never
a case. The file holds the user's own words, so it is written outside the repo's evals and a
developer scrubs a case before adding it to `gate_cases.json` by hand."""

import json
import math
import sqlite3
from dataclasses import dataclass, field
from datetime import UTC, datetime, tzinfo
from pathlib import Path
from typing import Any, Literal, cast

from atlas.api import ambient_decision
from atlas.store import (
    cards_log,
    heartbeat_file,
    observations,
    open_item_asks,
    open_items,
    wake_up_rows,
)
from atlas.store.wake_up_rows import WakeUpRow

type GateKind = Literal["mail", "slack", "calendar", "drive", "linear"]
# The changes the gate can build, by the kind its cases name them.
GATE_KINDS: dict[str, GateKind] = {
    "mail.changed": "mail",
    "slack.thread": "slack",
    "google.calendar": "calendar",
    "google.drive": "drive",
    "linear.issue": "linear",
}
_HEADERS = ("list_id", "precedence", "auto_submitted", "service_reason")
# How long the store keeps a change's words once the Decision model left it asleep, as said.
_KEPT = f"{observations.ASLEEP_WORDS_KEPT / observations.DAY:.0f} days"
_WORDS_GONE = f"the change's words: the store keeps them {_KEPT}, then only references"
_THREAD_GONE = (
    f"the email's words and its thread: the store keeps them {_KEPT}, then only the subject and"
    " sender's address"
)
_MARKS_GONE = (
    "the marks a list or a machine left on the email (List-Id, List-Unsubscribe, Precedence,"
    f" Auto-Submitted, why the service sent it, Gmail's Promotions): the store keeps them {_KEPT}"
)
# What no case carries, whatever the store keeps.
NEVER_CARRIED = (
    "the rules and standing checks as they stood then (a case has today's)",
    "an open item's already-told line",
    "the user's account and time zone",
)


@dataclass
class Misses:
    """The gate's corpus format (`items` and `cases`) and the review list beside it."""

    items: dict[str, dict[str, object]] = field(default_factory=dict[str, dict[str, object]])
    cases: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])
    review: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])

    def file(self) -> str:
        return json.dumps(
            {
                "note": "Built by `atlas trace misses` from a user's own profile. Scrub every"
                " real name and word before a case goes into gate_cases.json.",
                "items": self.items,
                "cases": self.cases,
                "review": self.review,
            },
            indent=2,
            ensure_ascii=False,
        )


def misses(database: sqlite3.Connection, *, since: float, until: float, memories: Path) -> Misses:
    """The misses among the changes received in [since, until), as of `until`; the rules and
    standing checks read from the profile's `memories` folder."""
    found = Misses()
    for line in cards_log.lines(database, since, until):
        missed = line.started.row_id if line.fate == "missed" else None
        row = wake_up_rows.find(database, missed) if missed else None
        if row is None:
            continue
        handled = observations.first_written(
            database, row.id, row.received_at, before=row.received_at + observations.MISS_WITHIN
        )
        hours = max(1, math.ceil(((handled or row.received_at) - row.received_at) / 3600))
        if row.task_id is None and row.source in GATE_KINDS:
            found.cases.append(_case(database, row, hours, memories, found.items))
        else:
            why = line.why if row.task_id else f"the gate has no kind for {row.source} yet"
            found.review.append(_reviewed(row, hours, why))
    return found


def said(found: Misses, out: Path, *, days: int, zone: tzinfo) -> str:
    """What the command prints: each case and what it lacks, the review list, and the scrub
    rule."""
    lines = [f"# Misses: the last {days} days, times in {zone}", ""]
    if found.cases:
        lines.append(f"Wrote {len(found.cases)} noise-eval case(s) to {out}:")
        for case in found.cases:
            then = case["then"]
            scores = ", ".join(f"{k} {v:.2f}" for k, v in sorted(then["scores"].items()))
            lines.append(
                f"- {case['id']}  {case['kind']} {_who(case)}, {_clock(then['at'], zone)}:"
                f" {case['why']} The Decision model gave {scores or 'no scores'}."
            )
            if then["missing"]:
                lines.append("  Missing: " + "; ".join(then["missing"]) + ".")
    if found.review:
        lines += [
            "",
            f"For review, not gate cases ({len(found.review)}), written to {out}: a Wake-up that"
            " ended with no card is Atlas's judgment, not the Decision model's.",
        ]
        lines += [
            f"- {_clock(each['at'], zone)}  {each['app']} from {each['sender'] or 'unknown'},"
            f" thread {each['thread']}, work {each['work'] or 'none'}: {each['why']}; the user"
            f" handled it within {_hours(each['handled_within_hours'])}."
            for each in found.review
        ]
    lines += [
        "",
        "Every case holds the user's own words, names and rules: scrub it of real names and"
        " words before it is committed, then add it to evals/noise/gate_cases.json by hand.",
        "No case carries " + ", ".join(NEVER_CARRIED) + ".",
    ]
    if found.cases:
        lines.append(
            "Run one on the Decision model: TYPESAFE_API_KEY=... uv run python -m"
            f" evals.noise.gate --cases {out} --case <id>"
        )
    return "\n".join(lines) + "\n"


def _case(
    database: sqlite3.Connection,
    row: WakeUpRow,
    hours: int,
    memories: Path,
    items: dict[str, dict[str, object]],
) -> dict[str, Any]:
    change = observations.find(database, row.id)
    assert change is not None
    decided_at, scores, picked, model = database.execute(
        "SELECT decided_at,scores_json,item_id,model FROM ambient_decisions WHERE observation_id=?",
        (row.id,),
    ).fetchone()
    context = change.context
    thinned = bool(context.get("context_expired") or context.get("context_truncated"))
    kind = GATE_KINDS[row.source]
    missing: list[str] = []
    case: dict[str, Any] = {
        "id": f"miss-{row.id[:8]}",
        "kind": kind,
        "expect": "wake",
        "why": f"The user handled it themselves within {_hours(hours)}.",
    }
    if kind == "mail":
        case |= _mail(change, thinned, missing)
    else:
        words = ambient_decision.words(change).removeprefix("What the message says: ")
        case["preview"] = "" if thinned else words
        missing += [_WORDS_GONE] if thinned else []
    open_then = open_items.open_at(database, decided_at)
    for item in open_then:
        items[item["id"]] = _item(database, item)
    memory = ambient_decision.rules(memories / "MEMORY.md")
    case |= {
        "items": [item["id"] for item in open_then],
        "rules": [rule.removeprefix("- ").strip() for rule in memory.splitlines() if rule.strip()],
        "checks": heartbeat_file.checks(_read(memories / "HEARTBEAT.md")),
        "then": {
            "change": row.id,
            "at": decided_at,
            "model": model,
            "scores": json.loads(scores or "null") or {},
            "picked": picked,
            "missing": missing,
        },
    }
    return case


def _mail(change: observations.Observation, thinned: bool, missing: list[str]) -> dict[str, Any]:
    """The email as the gate builds it: its thread (the email and the two before it, as the
    Decision model read them) and its marks."""
    context = change.context
    message = cast(dict[str, Any], context.get("message") or {})
    found = cast(dict[str, Any], context.get("current_thread") or {}).get("messages")
    sent = [m for m in cast(list[dict[str, Any]], found or []) if not m.get("draft")]
    ids = [m.get("message_id") for m in sent]
    end = ids.index(change.resource) + 1 if change.resource in ids else len(sent)
    thread = [
        {
            "sender": str(m.get("sender", "")),
            **({"to": str(m["to"])} if m.get("to") else {}),
            "subject": str(m.get("subject", "")),
            "text": str(m.get("text", "")),
        }
        for m in sent[max(0, end - 3) : end]
    ]
    if not thread:
        sender = cast(dict[str, Any], message.get("sender") or {})
        thread = [
            {
                "sender": str(sender.get("address") or ""),
                "subject": str(message.get("subject") or ""),
                "text": "",
            }
        ]
        missing.append(_THREAD_GONE)
    headers: dict[str, object] = {key: message[key] for key in _HEADERS if message.get(key)}
    if message.get("list_unsubscribe"):
        # Its link carries the user's own token; the Decision model is told only that it is there.
        headers["list_unsubscribe"] = "present"
    if message.get("promotion"):
        headers["promotion"] = True
    if thinned:
        missing.append(_MARKS_GONE)
    return {"thread": thread, **({"headers": headers} if headers else {})}


def _item(database: sqlite3.Connection, item: dict[str, Any]) -> dict[str, object]:
    now = open_items.get(database, item["id"])
    asked = open_item_asks.asked_words(database, now) if now else None
    return {
        "text": item["text"],
        "done_when": item["done_when"],
        "people": item.get("people", []),
        **({"asked": asked} if asked is not None else {}),
    }


def _reviewed(row: WakeUpRow, hours: int, why: str) -> dict[str, Any]:
    return {
        "change": row.id,
        "at": row.received_at,
        "app": row.source,
        "sender": row.sender,
        "thread": row.thread,
        "work": row.task_id,
        "why": why,
        "handled_within_hours": hours,
    }


def _hours(count: int) -> str:
    return f"{count} hour" + ("" if count == 1 else "s")


def _who(case: dict[str, Any]) -> str:
    thread = case.get("thread")
    return f"from {thread[-1]['sender']}" if thread else "change"


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""


def _clock(at: float, zone: tzinfo) -> str:
    return datetime.fromtimestamp(at, zone).strftime("%-d %b %H:%M")


def default_out(home: Path, now: datetime) -> Path:
    """Where the file goes unless the developer names one: the Admin's own Atlas home, outside
    the repo."""
    return home / "misses" / f"misses-{now.astimezone(UTC).strftime('%Y-%m-%dT%H-%M-%SZ')}.json"
