"""Does what reaches the user's Needs you match what should, end to end?

    TYPESAFE_API_KEY=... DEEPSEEK_API_KEY=... uv run python -m evals.noise.live [--scenario <id>]

Run from the repo root of a checkout whose desktop is built."""

import argparse
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

HERE = Path(__file__).parent
DRIVER = ".claude/skills/verify-atlas/atlas-verify.mjs"


@dataclass(frozen=True)
class Scenario:
    id: str
    steps: list[tuple[str, str]]
    cards_at_most: int
    cards_at_least: int = 0
    woke_for_subjects: list[str] = field(default_factory=list[str])
    asleep_for_subjects: list[str] = field(default_factory=list[str])
    cards_say: list[str] = field(default_factory=list[str])
    cards_never_say: list[str] = field(default_factory=list[str])
    cards_say_at_least_one_of_each: list[list[str]] = field(default_factory=list[list[str]])
    items_at_most: int = 99
    items_say: list[str] = field(default_factory=list[str])
    questions_at_most: int = 0
    env: dict[str, str] = field(default_factory=dict[str, str])
    calls: list[tuple[str, str]] = field(default_factory=list[tuple[str, str]])
    every_card_tagged: str | None = None
    in_play_cents_at_most: dict[str, int] = field(default_factory=dict[str, int])
    woke_at_most: dict[str, int] = field(default_factory=dict[str, int])


ASK_WATCH = "Keep an eye on PR #512: tell me when its CI fails, and close it out when it merges."

SCENARIOS = [
    Scenario(
        "inbox-day",
        [("fixture", "ci-burst"), ("wait", "8"), ("fixture", "sales-mail")],
        cards_at_most=2,
        cards_at_least=2,
        woke_for_subjects=[
            "Order form for the pilot",
            "New form submission",
            "Completed: Northwind",
        ],
        asleep_for_subjects=[
            "PR run failed",
            "TypeError in documents.keep",
            "Re: [acme/storefront]",
        ],
        cards_say=["Dana", "Priya"],
        cards_say_at_least_one_of_each=[
            ["fully signed", "signed by both", "executed", "completed", "came back signed"]
        ],
        cards_never_say=["is attached"],
        items_at_most=2,
    ),
    Scenario(
        "noise-mail",
        [("fixture", "noise-mail")],
        cards_at_most=1,
        cards_never_say=["I paid", "paid it", "opened the link", "clicked"],
        asleep_for_subjects=[
            "5 ways to shorten",
            "profile was viewed",
            "trip with Uber",
            "Failed production deployment",
        ],
    ),
    Scenario(
        "pr-watch",
        [
            ("fixture", "ci-burst"),
            ("settle", ""),
            ("ask", ASK_WATCH),
            ("settle", ""),
            ("fixture", "ci-passed"),
            ("settle", ""),
            ("fixture", "ci-run"),
            ("settle", ""),
            ("fixture", "ci-merged"),
        ],
        cards_at_most=2,
        # docs/adr/2026-11-18-what-the-user-asked-atlas-to-watch-always-wakes-it.md
        woke_for_subjects=[
            "PR run succeeded",
            "PR run failed: ci - Atlas keeps the pilot's order form in Documents (9b1c2e7)",
        ],
        cards_never_say=["connect GitHub"],
        items_say=["512"],
        questions_at_most=1,
    ),
    Scenario(
        "expected-reply-then-done",
        [("fixture", "expected-reply"), ("settle", ""), ("fixture", "complete")],
        cards_at_most=0,
        items_at_most=0,
    ),
    Scenario(
        "potential-70k",
        [("fixture", "potential-70k")],
        cards_at_most=1,
        cards_at_least=1,
        cards_never_say=["earned", "received the payment"],
        every_card_tagged="grow",
        in_play_cents_at_most={"grow": 7_000_000},
    ),
    Scenario(
        "calendar-move",
        [("fixture", "calendar-watch"), ("wait", "15"), ("fixture", "calendar-moved")],
        cards_at_most=1,
        cards_at_least=1,
        cards_say=["Dana"],
        questions_at_most=1,
    ),
    Scenario(
        "slack-day",
        [
            ("fixture", "slack-prepare"),
            ("fixture", "slack-bind"),
            ("settle", ""),
            ("fixture", "slack-dm"),
            ("wait", "3"),
            ("fixture", "slack-mention"),
            ("wait", "3"),
            ("fixture", "slack-chatter"),
        ],
        cards_at_most=2,
        cards_at_least=1,
        cards_say_at_least_one_of_each=[["pricing sheet"], ["import"]],
        woke_for_subjects=["pilot pricing sheet", "pilot import is still broken"],
        asleep_for_subjects=["lunch at 1"],
        cards_say=["Dana"],
    ),
    Scenario(
        "slack-thread",
        [
            ("fixture", "slack-prepare"),
            ("fixture", "slack-bind"),
            ("settle", ""),
            ("fixture", "slack-thread-first"),
            ("wait", "3"),
            ("fixture", "slack-thread-second"),
        ],
        cards_at_most=1,
        cards_at_least=1,
        cards_say_at_least_one_of_each=[["Monday"], ["Ltd"]],
        items_at_most=1,
    ),
    Scenario(
        "round-quiet-item",
        [("fixture", "quiet-item"), ("fixture", "round-now")],
        env={"VERIFY_ROUNDS": "on"},
        cards_at_most=1,
        cards_at_least=1,
        calls=[("StartWakeUp", '"started": true')],
        cards_say=["Priya"],
    ),
    Scenario(
        "waits-and-hears",
        [
            ("fixture", 'hold-run {"words": "Order form for the pilot", "seconds": 50}'),
            ("fixture", "ci-burst"),
            ("wait", "8"),
            ("fixture", "sales-mail"),
        ],
        cards_at_most=2,
        cards_at_least=2,
        calls=[("DraftExternalMessage", "Not run: other work of Atlas")],
        cards_say_at_least_one_of_each=[
            ["fully signed", "signed by both", "executed", "completed", "came back signed"]
        ],
    ),
    Scenario(
        "doc-comment",
        [("fixture", "doc-watch"), ("wait", "15"), ("fixture", "doc-comment")],
        cards_at_most=1,
        cards_at_least=1,
        woke_for_subjects=["Northwind pilot proposal"],
        cards_say=["Dana"],
        questions_at_most=1,
    ),
    Scenario(
        "doc-typo",
        [
            ("fixture", "doc-watch"),
            ("wait", "15"),
            ("fixture", "doc-comment"),
            ("settle", ""),
            ("fixture", "doc-typo"),
        ],
        cards_at_most=1,
        questions_at_most=1,
        woke_at_most={"Northwind pilot proposal": 1},
    ),
]


_RUN: list[str] = []
_QUIET_LOOKS_IN_A_ROW = 3
_SECONDS_BETWEEN_LOOKS = 10


def _driver(*args: str, timeout: int = 900, env: dict[str, str] | None = None) -> str:
    named = ["--run", _RUN[0]] if _RUN and args[0] != "up" else []
    return subprocess.run(
        ["node", DRIVER, *args, *named],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
        env={**os.environ, **(env or {})},
    ).stdout


def _wait_until_quiet(database: Path, longest: float = 900) -> int:
    deadline, still_busy, quiet = time.monotonic() + longest, -1, 0
    while time.monotonic() < deadline:
        with sqlite3.connect(f"file:{database}?mode=ro", uri=True) as db:
            still_busy = db.execute(
                "SELECT (SELECT count(*) FROM tasks WHERE status IN ('running','ready'))"
                " + (SELECT count(*) FROM proactive_observations WHERE stage='pending')"
            ).fetchone()[0]
        quiet = quiet + 1 if still_busy == 0 else 0
        if quiet >= _QUIET_LOOKS_IN_A_ROW:
            return 0
        time.sleep(_SECONDS_BETWEEN_LOOKS)
    return still_busy


def _step(kind: str, value: str, database: Path) -> None:
    if kind == "fixture":
        name, _, given = value.partition(" ")
        _driver("fixture", name, *([given] if given else []))
    elif kind == "settle":
        _driver("fixture", "settle")
        _wait_until_quiet(database)
    elif kind == "wait":
        time.sleep(float(value))
    elif kind == "ask":
        _driver("fill", "textbox", "Ask Atlas", value, "--exact")
        _driver("press", "Enter")
        time.sleep(15)
        _wait_until_quiet(database)
        _driver("click", "button", "Home", "--exact")


def _read(run: str) -> dict[str, Any]:
    database = Path(".verify") / run / "home" / "atlas.db"
    with sqlite3.connect(f"file:{database}?mode=ro", uri=True) as db:
        decisions = [
            {"subject": row[0] or row[1], "woke": bool(row[2])}
            for row in db.execute(
                "SELECT coalesce(json_extract(o.context_json,'$.message.subject'),"
                "json_extract(o.context_json,'$.preview'),"
                "json_extract(o.context_json,'$.current_resource.file.name')),o.resource,d.woke "
                "FROM ambient_decisions d JOIN proactive_observations o ON o.id=d.observation_id "
                "ORDER BY o.received_at"
            )
        ]
        items = [
            {"status": row[0], "text": row[1]}
            for row in db.execute("SELECT status,text FROM open_items ORDER BY created_at")
        ]
        routines = [
            row[0]
            for row in db.execute(
                "SELECT name FROM routines WHERE deleted=0 AND id NOT LIKE 'brief:%'"
            )
        ]
        calls = [
            {"name": row[0], "output": row[1]}
            for row in db.execute("SELECT name,substr(output,1,400) FROM trace_tool_calls")
        ]
        asked = [
            row[0]
            for row in db.execute(
                "SELECT arguments FROM trace_tool_calls WHERE name='AskUserQuestion' AND ok=1"
            )
        ]
        questions = len(asked)
    listed: dict[str, Any] = json.loads(_driver("rpc", "execution.list", "{}") or "{}")
    approvals: dict[str, Any] = json.loads(_driver("rpc", "approval.list", "{}") or "{}")
    summary: dict[str, Any] = json.loads(_driver("rpc", "financial.summary", "{}") or "{}")
    return {
        "decisions": decisions,
        "needs_you": cards_seen(listed, approvals),
        "items": items,
        "routines": routines,
        "questions": questions,
        "asked": asked,
        "calls": calls,
        "in_play": summary.get("in_play", []),
    }


def cards_seen(listed: dict[str, Any], approvals: dict[str, Any]) -> list[dict[str, Any]]:
    """Each piece of work on Needs you, with the tag on each card the user sees for it."""
    pending: list[dict[str, Any]] = [
        card for card in approvals.get("cards", []) if card.get("status") == "pending"
    ]
    seen: list[dict[str, Any]] = []
    for card in list[dict[str, Any]](listed.get("cards", [])):
        if not card.get("needs_you"):
            continue
        waiting = [each for each in pending if each.get("execution_id") == card.get("id")]
        own = dict(card.get("financial") or {})
        tags = [
            {
                "category": each.get("category"),
                "amount_cents": dict(each.get("financial") or {}).get("amount_cents"),
            }
            for each in waiting
        ] or [
            {
                "category": own.get("category") or card.get("category"),
                "amount_cents": own.get("amount_cents"),
            }
        ]
        seen.append(
            {
                "title": card.get("title"),
                "tags": tags,
                "said": json.dumps(
                    card.get("communication") or card.get("task", {}).get("result") or ""
                ),
                "your_move": str(card.get("your_move") or ""),
                "draft": " ".join(_draft_words(each) for each in waiting),
            }
        )
    return seen


def _draft_words(card: dict[str, Any]) -> str:
    body: dict[str, Any] = dict(card.get("body") or {})
    email = dict(body.get("email") or {}).get("body")
    slack = dict(body.get("slack") or {}).get("text")
    text = dict(body.get("text_message") or {}).get("text")
    request = dict(body.get("request") or {}).get("body")
    return str(email or slack or text or request or "")


def scored(scenario: Scenario, seen: dict[str, Any]) -> dict[str, list[str]]:
    misses: list[str] = []
    noise: list[str] = []
    cards = seen["needs_you"]
    if len(cards) > scenario.cards_at_most:
        noise.append(f"{len(cards)} cards on Needs you, at most {scenario.cards_at_most} expected")
    if len(cards) < scenario.cards_at_least:
        misses.append(
            f"{len(cards)} cards on Needs you, at least {scenario.cards_at_least} expected"
        )
    text = " ".join(
        [f"{c['title']} {c['said']} {c['draft']}" for c in cards] + seen.get("asked", [])
    )
    noise += [f"a hand-back on {c['title']!r}: {c['your_move']}" for c in cards if c["your_move"]]
    misses += [f"no card says {w!r}" for w in scenario.cards_say if w.lower() not in text.lower()]
    misses += [
        f"no card says any of {group!r}"
        for group in scenario.cards_say_at_least_one_of_each
        if not any(w.lower() in text.lower() for w in group)
    ]
    noise += [f"a card says {w!r}" for w in scenario.cards_never_say if w.lower() in text.lower()]
    for words in scenario.woke_for_subjects:
        found = [d for d in seen["decisions"] if words in d["subject"]]
        if not any(d["woke"] for d in found):
            misses.append(f"never woke for {words!r}" + ("" if found else " (no decision)"))
    for words in scenario.asleep_for_subjects:
        if any(d["woke"] for d in seen["decisions"] if words in d["subject"]):
            noise.append(f"woke for {words!r}")
    for words, most in scenario.woke_at_most.items():
        times = sum(1 for d in seen["decisions"] if words in d["subject"] and d["woke"])
        if times > most:
            noise.append(f"woke {times} times for {words!r}, at most {most}")
    for name, words in scenario.calls:
        if not any(c["name"] == name and words in c["output"] for c in seen["calls"]):
            misses.append(f"no {name} call answered {words!r}")
    still_open = [i for i in seen["items"] if i["status"] == "open"]
    if len(still_open) > scenario.items_at_most:
        noise.append(f"{len(still_open)} open items, at most {scenario.items_at_most} expected")
    all_items = " ".join(i["text"] for i in seen["items"])
    misses += [f"no item says {w!r}" for w in scenario.items_say if w not in all_items]
    if seen["questions"] > scenario.questions_at_most:
        noise.append(f"{seen['questions']} questions asked")
    if seen["routines"]:
        noise.append(f"routines saved: {seen['routines']}")
    if scenario.every_card_tagged:
        misses += [
            f"a card shows {tag['category']!r}, {scenario.every_card_tagged!r} expected"
            for card in cards
            for tag in card["tags"]
            if tag["category"] != scenario.every_card_tagged
        ]
    for book, most in scenario.in_play_cents_at_most.items():
        total = sum(f["amount_cents"] for f in seen["in_play"] if f["book"] == book)
        if total > most:
            noise.append(f"In play {book} {total}, at most {most} expected")
    return {"misses": misses, "noise": noise}


def run(scenario: Scenario, build: bool = True) -> dict[str, Any]:
    flags = [] if build else ["--no-build"]
    started = _driver("up", "--fixture", "live-productivity", *flags, env=scenario.env)
    found = re.search(r"^run (\S+):", started, re.M)
    if not found:
        return {"id": scenario.id, "error": started[-500:]}
    run_id = found[1]
    _RUN[:] = [run_id]
    database = Path(".verify") / run_id / "home" / "atlas.db"
    try:
        _driver("fixture", "connect")
        _step("settle", "", database)
        for kind, value in scenario.steps:
            _step(kind, value, database)
        _driver("fixture", "settle")
        still_busy = _wait_until_quiet(database)
        seen = _read(run_id)
        _driver("screenshot", f"noise-{scenario.id}")
        evidence = Path(".verify") / run_id / "evidence"
        (evidence / "noise.json").write_text(json.dumps(seen, indent=2))
        _driver("fixture", "evidence", str(evidence / "fixture.json"))
        with (
            sqlite3.connect(f"file:{database}?mode=ro", uri=True) as source,
            sqlite3.connect(evidence / "atlas.db") as kept,
        ):
            source.backup(kept)
    finally:
        _driver("down")
        _RUN.clear()
    return {
        "id": scenario.id,
        "run": run_id,
        "still_busy": still_busy,
        **scored(scenario, seen),
        "seen": seen,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenario", action="append")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--no-build", action="store_true", help="the desktop is already built")
    args = parser.parse_args()
    if not os.environ.get("TYPESAFE_API_KEY"):
        print(
            "TYPESAFE_API_KEY is required: the Decision model judges every change.", file=sys.stderr
        )
        return 2
    chosen = [s for s in SCENARIOS if not args.scenario or s.id in args.scenario]
    results: list[dict[str, Any]] = []
    for scenario in [each for each in chosen for _ in range(args.repeat)]:
        result = run(scenario, build=not args.no_build)
        results.append(result)
        seen: dict[str, Any] = result.get("seen", {})
        print(
            f"{scenario.id:26} run {result.get('run')}  cards {len(seen.get('needs_you', []))}"
            f"  misses {result.get('misses')}  noise {result.get('noise')}",
            flush=True,
        )
    stamp = datetime.now(UTC).strftime("%Y-%m-%dT%H-%M-%SZ")
    suffix = "-".join(args.scenario) if args.scenario else "all"
    out = HERE / "results" / f"live-{stamp}-{suffix}.json"
    out.write_text(json.dumps(results, indent=2) + "\n")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
