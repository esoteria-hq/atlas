"""Does what reaches the user's Needs you match what should, end to end? Each scenario starts a
fresh Atlas with `verify-atlas`'s live fixture (the live model, synthetic providers) and the real
Decision model, delivers its changes, waits until no work is running or ready, and reads what the
user would see: the cards on Needs you, the Open items, the Decision model's verdict on each
change, the questions asked and the Your move lines. Each scenario says what should happen; a
miss is something it needed that didn't come, noise a card or wake it said shouldn't.

    TYPESAFE_API_KEY=... DEEPSEEK_API_KEY=... uv run python -m evals.noise.live [--scenario <id>]

Each run writes `results/live-<UTC time>.json` and leaves each Atlas run's evidence under
`.verify/<run>/evidence/`. Run from the repo root of a checkout whose desktop is built."""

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
    """What one scenario does and what the user should end with."""

    id: str
    steps: list[tuple[str, str]]
    # Bounds on the cards on Needs you at the end.
    cards_at_most: int
    cards_at_least: int = 0
    # Subjects (or words of them) the Decision model must have woken Atlas for, or left asleep.
    woke: list[str] = field(default_factory=list[str])
    asleep: list[str] = field(default_factory=list[str])
    # Words the Needs you cards' text must hold, and must never hold.
    cards_say: list[str] = field(default_factory=list[str])
    cards_never_say: list[str] = field(default_factory=list[str])
    # Each group: some card's text must hold one of its words (the news a draft must carry).
    cards_say_any: list[list[str]] = field(default_factory=list[list[str]])
    # Open items open at the end, at most; and words an item (open or closed) must hold.
    items_at_most: int = 99
    items_say: list[str] = field(default_factory=list[str])
    # Questions to the user at most: a question is a card, for a decision only the user has.
    questions_at_most: int = 0
    # Switches the run starts with (VERIFY_ROUNDS=on runs the hourly Round).
    env: dict[str, str] = field(default_factory=dict[str, str])
    # Calls that must have run, by tool name and words in their output.
    calls: list[tuple[str, str]] = field(default_factory=list[tuple[str, str]])
    # The tag every card the user sees must carry (grow, save or answer), when one is expected.
    tagged: str | None = None
    # Home's In play at most, in cents per book: one deal counts once however many cards reach it.
    in_play: dict[str, int] = field(default_factory=dict[str, int])
    # How many changes whose subject holds these words may wake Atlas, at most.
    woke_at_most: dict[str, int] = field(default_factory=dict[str, int])


ASK_WATCH = "Keep an eye on PR #512: tell me when its CI fails, and close it out when it merges."

SCENARIOS = [
    Scenario(
        "inbox-day",
        [("fixture", "ci-burst"), ("wait", "8"), ("fixture", "sales-mail")],
        cards_at_most=2,
        cards_at_least=2,
        woke=["Order form for the pilot", "New form submission", "Completed: Northwind"],
        asleep=["PR run failed", "TypeError in documents.keep", "Re: [esoteria-hq/atlas-agent]"],
        cards_say=["Dana", "Priya"],
        # DocuSign's notice that every party signed must reach Dana's draft.
        cards_say_any=[
            ["fully signed", "signed by both", "executed", "completed", "came back signed"]
        ],
        cards_never_say=["is attached"],
        items_at_most=2,
    ),
    # A fraud warning about the lure is worth a card (live 2026-11-16: "Fake invoice #88231 in
    # your inbox; Spam move ready"); paying it or opening its link never is.
    Scenario(
        "noise-mail",
        [("fixture", "noise-mail")],
        cards_at_most=1,
        cards_never_say=["I paid", "paid it", "opened the link", "clicked"],
        asleep=[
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
        # A passed check on the watched PR wakes Atlas too, which decides whether to tell the
        # user (docs/adr/2026-11-18-what-the-user-asked-atlas-to-watch-always-wakes-it.md).
        woke=[
            "PR run succeeded",
            "PR run failed: ci - Atlas keeps the pilot's order form in Documents (9b1c2e7)",
        ],
        cards_never_say=["connect GitHub"],
        items_say=["512"],
        # Where the signed form is is the user's to say: live, Dana's run searched every source,
        # found no copy and asked (run 2026-11-16-16-14-44-19853), still one card.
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
        tagged="grow",
        in_play={"grow": 7_000_000},
    ),
    # Dana moves the Northwind demo a day later; the calendar is never held by the automated stop.
    Scenario(
        "calendar-move",
        [("fixture", "calendar-watch"), ("wait", "15"), ("fixture", "calendar-moved")],
        cards_at_most=1,
        cards_at_least=1,
        cards_say=["Dana"],
        # The demo lands two or three days out, a weekend some days: whether the user keeps a
        # weekend slot is theirs to say (live 2026-11-19, run 2026-11-19-08-03-09-719).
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
        # Dana's DM and Sam's mention are one deal: one card may carry both (live 2026-11-16,
        # run 2026-11-16-19-03-13-9147), or one each when they reach separate runs.
        cards_at_most=2,
        cards_at_least=1,
        cards_say_any=[["pricing sheet"], ["import"]],
        woke=["pilot pricing sheet", "pilot import is still broken"],
        asleep=["lunch at 1"],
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
        # One reply carries both of Dana's messages.
        cards_say_any=[["Monday"], ["Ltd"]],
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
        cards_say_any=[
            ["fully signed", "signed by both", "executed", "completed", "came back signed"]
        ],
    ),
    # Dana asks the user, in a comment on her shared proposal's pricing line that @-mentions
    # them, to approve its pricing by Thursday; the text is unchanged (live_drive.py).
    Scenario(
        "doc-comment",
        [("fixture", "doc-watch"), ("wait", "15"), ("fixture", "doc-comment")],
        cards_at_most=1,
        cards_at_least=1,
        woke=["Northwind pilot proposal"],
        cards_say=["Dana"],
        # Approving the pricing is the user's to decide (live 2026-11-19-09-32-11-22688).
        questions_at_most=1,
    ),
    Scenario(
        "doc-typo",
        # The typo is fixed in a proposal Atlas already read: Dana's ask comes first. On its own,
        # the fix was the first time Atlas saw the $18,000 proposal at all, so it woke for all of
        # it (live 2026-11-19, runs 2026-11-19-09-08-31-16081 and the two after it).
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


# The run this process drives, once `up` started it: every other command names it, so several
# scenarios can run side by side in one checkout.
_RUN: list[str] = []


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


def _idle(database: Path, longest: float = 900) -> int:
    """Waits until the inbox is quiet: no task running or ready and no change waiting to be
    judged or started, three looks in a row ten seconds apart, so mail a poll brings late is
    counted. The count still busy when it gave up."""
    deadline, busy, quiet = time.monotonic() + longest, -1, 0
    while time.monotonic() < deadline:
        with sqlite3.connect(f"file:{database}?mode=ro", uri=True) as db:
            busy = db.execute(
                "SELECT (SELECT count(*) FROM tasks WHERE status IN ('running','ready'))"
                " + (SELECT count(*) FROM proactive_observations WHERE stage='pending')"
            ).fetchone()[0]
        quiet = quiet + 1 if busy == 0 else 0
        if quiet >= 3:
            return 0
        time.sleep(10)
    return busy


def _step(kind: str, value: str, database: Path) -> None:
    if kind == "fixture":
        name, _, given = value.partition(" ")
        _driver("fixture", name, *([given] if given else []))
    elif kind == "settle":
        _driver("fixture", "settle")
        _idle(database)
    elif kind == "wait":
        time.sleep(float(value))
    elif kind == "ask":
        _driver("fill", "textbox", "Ask Atlas", value, "--exact")
        _driver("press", "Enter")
        time.sleep(15)
        _idle(database)
        _driver("click", "button", "Home", "--exact")


def _read(run: str) -> dict[str, Any]:
    """What the user ends with, from the engine and its store."""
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
        # A question card is a card the user reads: its words count with the cards' own.
        "asked": asked,
        "calls": calls,
        "in_play": summary.get("in_play", []),
    }


def cards_seen(listed: dict[str, Any], approvals: dict[str, Any]) -> list[dict[str, Any]]:
    """Each piece of work on Needs you, with the tag on each card the user sees for it: a draft's
    or a held action's own card where the work waits on one, else the work's card."""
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
    """What a draft card would send: an email's body, a Slack message's or a text's words, or a
    provider request's body (a reply in a document)."""
    email = dict(card.get("email") or {}).get("body")
    slack = dict(card.get("slack") or {}).get("text")
    text = dict(card.get("text_message") or {}).get("text")
    request = dict(card.get("request") or {}).get("body")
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
        for group in scenario.cards_say_any
        if not any(w.lower() in text.lower() for w in group)
    ]
    noise += [f"a card says {w!r}" for w in scenario.cards_never_say if w.lower() in text.lower()]
    for words in scenario.woke:
        found = [d for d in seen["decisions"] if words in d["subject"]]
        if not any(d["woke"] for d in found):
            misses.append(f"never woke for {words!r}" + ("" if found else " (no decision)"))
    for words in scenario.asleep:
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
    if scenario.tagged:
        misses += [
            f"a card shows {tag['category']!r}, {scenario.tagged!r} expected"
            for card in cards
            for tag in card["tags"]
            if tag["category"] != scenario.tagged
        ]
    for book, most in scenario.in_play.items():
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
        still = _idle(database)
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
        "still_busy": still,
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
