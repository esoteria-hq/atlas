"""Does what reaches the user's Needs you match what should, end to end?

    TYPESAFE_API_KEY=... OPENAI_API_KEY=... uv run python -m evals.noise.live \\
        --model gpt-6-luna [--scenario <id>]
"""

from __future__ import annotations

import argparse
import contextlib
import importlib.util
import json
import os
import sqlite3
import sys
import tempfile
import time
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import httpx2
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from atlas import config
from atlas.api import auth
from atlas.harness.model_apis import api_of
from evals.runner import task_models_file, vault_key
from tests.api.rep_client import browser_beside
from tests.api.rpc import Rpc, RpcError

type Json = dict[str, Any]

HERE = Path(__file__).parent
REPO_ROOT = HERE.parent.parent
VERIFY_ATLAS_DIR = REPO_ROOT / ".claude" / "skills" / "verify-atlas"
_fixture_engine_module: Any = None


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


_QUIET_LOOKS_IN_A_ROW = 3
_SECONDS_BETWEEN_LOOKS = 3.0
_DEFAULT_LONGEST_SECONDS = 900.0
_AUTH_TOKEN = "dev"


class _RpcSession:
    """Reconnectable `/ws` client so rapid fixture streaming never aborts a live noise run."""

    def __init__(self, client: TestClient) -> None:
        self._client = client
        self._stack = contextlib.ExitStack()
        self.rpc = self._open()

    def _open(self) -> Rpc:
        return Rpc(self._stack.enter_context(self._client.websocket_connect("/ws")))

    def __enter__(self) -> _RpcSession:
        return self

    def __exit__(self, *_: object) -> None:
        self._stack.close()

    def call(self, method: str, params: Json | None = None) -> Json:
        try:
            return self.rpc.call(method, params)
        except WebSocketDisconnect:
            self.reconnect()
            return self.rpc.call(method, params)

    def drain(self) -> None:
        try:
            self.rpc.received()
        except WebSocketDisconnect:
            self.reconnect()

    def reconnect(self) -> None:
        self._stack.close()
        self._stack = contextlib.ExitStack()
        self.rpc = self._open()


def _load_fixture_engine() -> Any:
    global _fixture_engine_module
    if _fixture_engine_module is not None:
        return _fixture_engine_module
    verify_dir = str(VERIFY_ATLAS_DIR)
    if verify_dir not in sys.path:
        sys.path.insert(0, verify_dir)
    spec = importlib.util.spec_from_file_location(
        "verify_atlas_live_productivity_engine", VERIFY_ATLAS_DIR / "live-productivity-engine.py"
    )
    assert spec and spec.loader
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    _fixture_engine_module = loaded
    return loaded


def _restore_env(saved: dict[str, str | None]) -> None:
    for key, value in saved.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value


def _connect_fixture(
    session: _RpcSession,
    client: TestClient,
    browser: TestClient,
    database: Path,
    *,
    quiet_looks: int,
    look_every: float,
    longest: float,
) -> None:
    for provider in ("linear", "google"):
        begun = session.call("connection.start", {"provider": provider})
        state = dict(parse_qsl(urlsplit(str(begun["url"])).query))["state"]
        code = "verification-google-code" if provider == "google" else "code"
        returned = browser.get("/oauth/callback", params={"state": state, "code": code})
        if returned.status_code >= 400:
            raise RuntimeError(f"{provider} fixture sign-in failed: {returned.status_code}")
    accounts = session.call("connection.list")["connections"]
    linear = next(account for account in accounts if account["provider"] == "linear")
    bound = client.post(
        "/verification/scenario", json={"scenario": "bind", "connection_id": linear["id"]}
    )
    if bound.status_code >= 400:
        raise RuntimeError(f"fixture binding failed: {bound.text}")
    _settle(
        session, client, database, quiet_looks=quiet_looks, look_every=look_every, longest=longest
    )


def _deliver_fixture(
    session: _RpcSession, client: TestClient, browser: TestClient, value: str
) -> None:
    name, _, given = value.partition(" ")
    body: Json = {"scenario": name, **(json.loads(given) if given else {})}
    response = client.post("/verification/scenario", json=body)
    setup: Json = response.json()
    if response.status_code >= 400:
        raise RuntimeError(f"fixture {name} failed: {setup}")
    if setup.get("slack"):
        delivered = browser.post(
            f"/events/slack/{setup['route']}",
            content=str(setup["raw"]),
            headers={
                "x-slack-request-timestamp": str(setup["timestamp"]),
                "x-slack-signature": str(setup["signature"]),
                "content-type": "application/json",
            },
        )
        if delivered.status_code >= 400:
            raise RuntimeError(f"slack delivery failed: {delivered.status_code}")
    elif setup.get("code"):
        begun = session.call("connection.start", {"provider": "slack"})
        state = dict(parse_qsl(urlsplit(str(begun["url"])).query))["state"]
        returned = browser.get(
            "/oauth/callback", params={"state": state, "code": str(setup["code"])}
        )
        if returned.status_code >= 400:
            raise RuntimeError(f"slack fixture sign-in failed: {returned.status_code}")
    elif setup.get("raw"):
        delivered = browser.post(
            f"/events/linear/{setup['route']}",
            content=str(setup["raw"]),
            headers={
                "Linear-Signature": str(setup["signature"]),
                "Linear-Delivery": str(setup["delivery"]),
            },
        )
        if delivered.status_code >= 400:
            raise RuntimeError(f"linear delivery failed: {delivered.status_code}")


def _busy_count(session: _RpcSession, client: TestClient, database: Path) -> int:
    session.drain()
    sources = session.call("source.list")["connections"]
    source_pending = sum(int(source.get("pending") or 0) for source in sources)
    pending_resp = client.get("/verification/pending")
    pending_data: Json = pending_resp.json() if pending_resp.is_success else {}
    fixture_pending = int(pending_data.get("connections") or 0) + int(
        pending_data.get("observations") or 0
    )
    tasks_list = session.call("task.list")["tasks"]
    active_tasks = sum(1 for task in tasks_list if task["status"] in {"ready", "running"})
    db_busy = 0
    if database.is_file():
        with sqlite3.connect(f"file:{database}?mode=ro", uri=True) as db:
            db_busy = int(
                db.execute(
                    "SELECT (SELECT count(*) FROM tasks WHERE status IN ('running','ready'))"
                    " + (SELECT count(*) FROM proactive_observations WHERE stage='pending')"
                ).fetchone()[0]
            )
    return source_pending + fixture_pending + active_tasks + db_busy


def _settle(
    session: _RpcSession,
    client: TestClient,
    database: Path,
    *,
    quiet_looks: int = _QUIET_LOOKS_IN_A_ROW,
    look_every: float = _SECONDS_BETWEEN_LOOKS,
    longest: float = _DEFAULT_LONGEST_SECONDS,
) -> int:
    deadline = time.monotonic() + longest
    still_busy, quiet = -1, 0
    while time.monotonic() < deadline:
        still_busy = _busy_count(session, client, database)
        quiet = quiet + 1 if still_busy == 0 else 0
        if quiet >= quiet_looks:
            return 0
        time.sleep(look_every)
    return max(still_busy, 1)


def _step(
    kind: str,
    value: str,
    session: _RpcSession,
    client: TestClient,
    browser: TestClient,
    database: Path,
    *,
    quiet_looks: int,
    look_every: float,
    longest: float,
) -> None:
    if kind == "fixture":
        _deliver_fixture(session, client, browser, value)
    elif kind == "settle":
        _settle(
            session,
            client,
            database,
            quiet_looks=quiet_looks,
            look_every=look_every,
            longest=longest,
        )
    elif kind == "wait":
        time.sleep(float(value))
    elif kind == "ask":
        chat_id = str(session.call("session.create")["session_id"])
        session.call("prompt.submit", {"session_id": chat_id, "text": value})
        _settle(
            session,
            client,
            database,
            quiet_looks=quiet_looks,
            look_every=look_every,
            longest=longest,
        )


def _read(session: _RpcSession, database: Path) -> Json:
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
    listed = session.call("execution.list", {})
    approvals = session.call("approval.list", {})
    summary = session.call("financial.summary", {})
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


def _error_row(scenario: Scenario, model: str, run_id: str, message: str) -> Json:
    return {
        "id": scenario.id,
        "model": model,
        "run": run_id,
        "error": message,
        "still_busy": 0,
        "misses": [],
        "noise": [],
        "passed": False,
    }


def run(
    scenario: Scenario,
    build: bool = False,
    *,
    model: str | None = None,
    upstream: httpx2.AsyncBaseTransport | None = None,
    decider: Any | None = None,
    quiet_looks: int = _QUIET_LOOKS_IN_A_ROW,
    look_every: float = _SECONDS_BETWEEN_LOOKS,
    longest: float = _DEFAULT_LONGEST_SECONDS,
) -> Json:
    _ = build
    chosen_model = model or config.language_model().model
    run_id = f"{datetime.now(UTC):%Y-%m-%d-%H-%M-%S}-{os.getpid()}"
    api = api_of(chosen_model)
    key = os.environ.get(api.key_name)
    if upstream is None and not key:
        return _error_row(
            scenario, chosen_model, run_id, f"{api.key_name} is required for {chosen_model}."
        )
    env_keys = ("ATLAS_HOME", "ATLAS_VAULT_KEY", *scenario.env)
    saved = {name: os.environ.get(name) for name in env_keys}
    try:
        with (
            tempfile.TemporaryDirectory(prefix="atlas-noise-live-") as home,
            task_models_file(Path(home), chosen_model),
        ):
            os.environ["ATLAS_HOME"] = home
            os.environ["ATLAS_VAULT_KEY"] = vault_key()
            os.environ.update(scenario.env)
            engine_mod = _load_fixture_engine()
            engine_mod.write_ups_only()
            config.save_rep_timezone("UTC")
            fixture = engine_mod.LiveFixture(
                key or "sk-eval-synthetic", upstream=upstream, base_url=api.base_url
            )
            if decider is not None:
                fixture.decider = decider
            app = engine_mod.application(
                fixture, language_model=replace(config.language_model(), model=chosen_model)
            )
            auth.save_token(_AUTH_TOKEN)
            database = Path(home) / "atlas.db"
            with (
                TestClient(app, headers={"Authorization": f"Bearer {_AUTH_TOKEN}"}) as client,
                _RpcSession(client) as session,
                browser_beside(client) as browser,
            ):
                _connect_fixture(
                    session,
                    client,
                    browser,
                    database,
                    quiet_looks=quiet_looks,
                    look_every=look_every,
                    longest=longest,
                )
                for kind, value in scenario.steps:
                    _step(
                        kind,
                        value,
                        session,
                        client,
                        browser,
                        database,
                        quiet_looks=quiet_looks,
                        look_every=look_every,
                        longest=longest,
                    )
                still_busy = _settle(
                    session,
                    client,
                    database,
                    quiet_looks=quiet_looks,
                    look_every=look_every,
                    longest=longest,
                )
                seen = _read(session, database)
    except (RpcError, RuntimeError, ValueError, OSError) as error:
        return _error_row(scenario, chosen_model, run_id, str(error))
    finally:
        _restore_env(saved)
    verdict = scored(scenario, seen)
    return {
        "id": scenario.id,
        "model": chosen_model,
        "run": run_id,
        "still_busy": still_busy,
        **verdict,
        "passed": not verdict["misses"] and not verdict["noise"] and not still_busy,
        "seen": seen,
    }


def _summarize(results: list[Json]) -> Json:
    passed = 0
    with_miss = 0
    with_noise = 0
    infra_errors = 0
    for row in results:
        if row.get("error"):
            infra_errors += 1
            continue
        misses = bool(row.get("misses"))
        noises = bool(row.get("noise"))
        busy = bool(row.get("still_busy"))
        if misses:
            with_miss += 1
        if noises:
            with_noise += 1
        if not misses and not noises and not busy:
            passed += 1
    return {
        "scenarios": len(results),
        "passed": passed,
        "with_miss": with_miss,
        "with_noise": with_noise,
        "infra_errors": infra_errors,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", action="append")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--model", default=None, help="language model to evaluate")
    parser.add_argument("--limit", type=int, default=None, help="maximum scenarios to run")
    parser.add_argument("--out", type=Path, default=None, help="path for the JSON report")
    parser.add_argument(
        "--no-build", action="store_true", help="kept for CLI compatibility; runs headless"
    )
    args = parser.parse_args(argv)
    if not os.environ.get("TYPESAFE_API_KEY"):
        print(
            "TYPESAFE_API_KEY is required: the Decision model judges every change.", file=sys.stderr
        )
        return 2
    chosen_model = args.model or config.language_model().model
    chosen = [s for s in SCENARIOS if not args.scenario or s.id in args.scenario]
    if args.limit is not None:
        chosen = chosen[: args.limit]
    results: list[Json] = []
    for scenario in [each for each in chosen for _ in range(args.repeat)]:
        result = run(scenario, build=not args.no_build, model=chosen_model)
        results.append(result)
        seen: Json = result.get("seen", {})
        status = (
            f"error={result['error']}"
            if result.get("error")
            else (
                f"cards {len(seen.get('needs_you', []))}  misses {result.get('misses')}"
                f"  noise {result.get('noise')}"
            )
        )
        print(f"{scenario.id:26} run {result.get('run')}  {status}", flush=True)
    stamp = datetime.now(UTC).strftime("%Y-%m-%dT%H-%M-%SZ")
    suffix = "-".join(args.scenario) if args.scenario else "all"
    out = args.out or (HERE / "results" / f"live-{stamp}-{suffix}.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    report = {
        "model": chosen_model,
        "run_at": datetime.now(UTC).isoformat(),
        "summary": _summarize(results),
        "cases": results,
    }
    out.write_text(json.dumps(report, indent=2) + "\n")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
