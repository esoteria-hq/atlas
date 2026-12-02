"""Does the Decision model wake Atlas for what matters, and only that? Each case in
`gate_cases.json` is one change in the user's apps with the user's open items, rules and standing
checks, labelled `wake`, `asleep` or `either`. The runner builds each change as Atlas records it,
asks the real Decision model through Atlas's own rubric and state (`api.ambient_decision`), and
scores the verdict Atlas would reach: a miss is a `wake` case left asleep, noise an `asleep` case
woken, and a flip a case whose verdict differs between repeats. An `either` case is reported,
never scored.

    TYPESAFE_API_KEY=... uv run python -m evals.noise.gate [--repeat 3] [--case <id>]

`--cases <file>` runs another file of cases in the same format, such as the misses `atlas trace
misses` writes. Each run writes `results/gate-<UTC time>.json`."""

import argparse
import asyncio
import json
import os
import sqlite3
import sys
import tempfile
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from statistics import mean
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast

if TYPE_CHECKING:
    from atlas.store.open_items import Item

HERE = Path(__file__).parent
CASES = HERE / "gate_cases.json"
EXPECT = frozenset({"wake", "asleep", "either"})


@dataclass(frozen=True)
class Verdict:
    woke: bool
    stops: list[str]
    yes: dict[str, float]
    picked: str | None


def _observation(case: dict[str, Any], at: float) -> Any:
    """The change as Atlas records it: an email with its thread and list marks, else its preview."""
    from atlas.store.observations import Observation, ObservationSource

    source: ObservationSource = {
        "mail": "mail.changed",
        "slack": "slack.thread",
        "calendar": "google.calendar",
        "drive": "google.drive",
        "linear": "linear.issue",
    }[case["kind"]]  # pyright: ignore[reportAssignmentType] - the five apps the cases use
    if case["kind"] != "mail":
        return Observation(source, "conn-1", case["id"], "1", at, {"preview": case["preview"]})
    thread = case["thread"]
    messages = [
        {
            "message_id": f"{case['id']}-{n}",
            "sender": each["sender"],
            "to": each.get("to", "Me <user@acme.com>"),
            "date": f"Mon, 16 Nov 2026 {9 + n:02d}:00:00 +0000",
            "subject": each["subject"],
            "text": each["text"],
        }
        for n, each in enumerate(thread)
    ]
    last, headers = thread[-1], case.get("headers", {})
    header = {
        "thread_id": case["id"],
        "subject": last["subject"],
        "sender": {"address": last["sender"].split("<")[-1].rstrip(">"), "name": ""},
        **{
            key: headers[key]
            for key in ("list_id", "precedence", "auto_submitted", "service_reason")
            if key in headers
        },
        **(
            {"list_unsubscribe": headers["list_unsubscribe"]}
            if "list_unsubscribe" in headers
            else {}
        ),
        **({"promotion": True} if headers.get("promotion") else {}),
    }
    return Observation(
        source,
        "conn-1",
        messages[-1]["message_id"],
        "1",
        at,
        {"message": header, "current_thread": {"messages": messages}},
    )


def load(path: Path = CASES) -> dict[str, Any]:
    """The cases at `path` and the open items they name, each checked the way the runner builds
    it, so a case in a format the runner can't read fails here, not mid-run."""
    corpus: dict[str, Any] = json.loads(path.read_text())
    items: dict[str, Any] = corpus["items"]
    for case in corpus["cases"]:
        name = case["id"]
        if case["expect"] not in EXPECT or not case["why"]:
            raise ValueError(f"{name}: expect is one of {sorted(EXPECT)}, with a why")
        if unknown := set(case.get("items", [])) - set(items):
            raise ValueError(f"{name}: no open item {sorted(unknown)}")
        if not all(
            isinstance(each, str) for each in [*case.get("rules", []), *case.get("checks", [])]
        ):
            raise ValueError(f"{name}: rules and checks are lines of words")
        _observation(case, 0.0)
        _world_items(case, items)
    return corpus


def _world(home: Path, case: dict[str, Any], items: dict[str, Any]) -> list[Any]:
    """The user's rules and standing checks written where Atlas reads them, and the case's open
    items, which `_item_line` reads as Atlas's own."""
    memories = home / "memories"
    memories.mkdir(parents=True, exist_ok=True)
    rules = "".join(f"- {rule}\n" for rule in case.get("rules", []))
    (memories / "MEMORY.md").write_text(f"# Memory\n\n## Preferences\n{rules}\n")
    (memories / "HEARTBEAT.md").write_text("".join(f"- {c}\n" for c in case.get("checks", [])))
    return _world_items(case, items)


def _world_items(case: dict[str, Any], items: dict[str, Any]) -> list[Any]:
    return [
        SimpleNamespace(
            id=key,
            text=items[key]["text"],
            done_when=items[key]["done_when"],
            people_json=json.dumps(items[key]["people"]),
            asked=items[key].get("asked") or None,
        )
        for key in case.get("items", [])
    ]


async def _decide(
    case: dict[str, Any], items: dict[str, Any], home: Path, database: Any
) -> Verdict:
    from atlas import config
    from atlas.api import ambient_decision
    from atlas.integrations.typesafe import TypeSafe

    open_now = _world(home, case, items)
    observation = _observation(case, time.time())
    asked = ambient_decision.questions(observation.source, open_now)
    reads = cast(Any, SimpleNamespace(database=database))  # state reads only its database
    state = ambient_decision.state(reads, observation, open_now)
    setting = config.decision_model()
    key = os.environ["TYPESAFE_API_KEY"]
    answers = await TypeSafe(key).decide(setting.model, state, asked, within=15)
    answers = ambient_decision.settled(observation, answers)
    picked = answers.picked.get("which_item")
    # As `ambient_decision.watched`, for the eval's made-up items: news Jev matches to an item the
    # user asked Atlas to watch always wakes Atlas, whatever the stops say.
    watched = any(item.id == picked and item.asked for item in open_now)
    return Verdict(
        ambient_decision.woke(answers, setting) or watched,
        ambient_decision.stops(answers, setting),
        answers.yes,
        picked,
    )


def _scored(case: dict[str, Any], verdicts: list[Verdict]) -> dict[str, Any]:
    woke = [v.woke for v in verdicts]
    expect = case["expect"]
    outcome = "wake" if all(woke) else "asleep" if not any(woke) else "flips"
    if expect == "either":
        mark = "either"
    elif outcome == "flips":
        mark = "flip"
    elif outcome == expect:
        mark = "ok"
    else:
        mark = "miss" if expect == "wake" else "noise"
    want_item = case.get("item")
    picks = [v.picked for v in verdicts]
    return {
        "id": case["id"],
        "expect": expect,
        "outcome": outcome,
        "mark": mark,
        "why": case["why"],
        "item_expected": want_item,
        "item_picked": picks,
        "item_ok": None if want_item is None else all(p == want_item for p in picks),
        "stops": sorted({s for v in verdicts for s in v.stops}),
        "mean_scores": {
            name: round(mean(v.yes.get(name, 0.0) for v in verdicts), 2)
            for name in sorted({n for v in verdicts for n in v.yes})
        },
    }


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--case", action="append")
    parser.add_argument("--cases", type=Path, default=CASES, help="a file of cases to run instead")
    args = parser.parse_args()
    if not os.environ.get("TYPESAFE_API_KEY"):
        print("TYPESAFE_API_KEY is required.", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["ATLAS_HOME"] = tmp
        from atlas.api import ambient_decision
        from atlas.store.db import connect

        # The eval's items are made up, not from a run: whether the user asked for one is its own.
        def asked(_database: sqlite3.Connection, item: "Item") -> str | None:
            return getattr(item, "asked", None)

        ambient_decision.asked_words = asked
        database = connect()
        corpus = load(args.cases)
        cases = [c for c in corpus["cases"] if not args.case or c["id"] in args.case]
        rows: list[dict[str, Any]] = []
        for case in cases:
            verdicts = [
                await _decide(case, corpus["items"], Path(tmp), database)
                for _ in range(args.repeat)
            ]
            row = _scored(case, verdicts)
            rows.append(row)
            print(
                f"{row['mark']:6} {row['id']:34} expect {row['expect']:6} got {row['outcome']:6}"
                + (f"  stops {row['stops']}" if row["stops"] else "")
                + ("" if row["item_ok"] in (None, True) else f"  item {row['item_picked']}")
            )
        database.close()
    marks: list[str] = [str(r["mark"]) for r in rows]
    summary = {
        "cases": len(rows),
        "repeat": args.repeat,
        "ok": marks.count("ok"),
        "miss": marks.count("miss"),
        "noise": marks.count("noise"),
        "flip": marks.count("flip"),
        "either": marks.count("either"),
        "item_wrong": sum(1 for r in rows if r["item_ok"] is False),
    }
    print(json.dumps(summary))
    stamp = datetime.now(UTC).strftime("%Y-%m-%dT%H-%M-%SZ")
    out = HERE / "results" / f"gate-{stamp}.json"
    out.write_text(json.dumps({"summary": summary, "cases": rows}, indent=2) + "\n")
    print(f"wrote {out.relative_to(HERE.parent.parent)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
