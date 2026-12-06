"""Compare tool disclosure and evaluate durable preferences through Atlas's public API."""

import argparse
import json
import os
import tempfile
import time
from collections.abc import Generator
from contextlib import closing, contextmanager
from dataclasses import asdict, replace
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi import FastAPI
from openai import AsyncOpenAI

from atlas import config, paths
from atlas.api.app import create_app
from atlas.harness.model_apis import api_of
from atlas.harness.prompt import build_system_prompt, prompt_version
from atlas.integrations.providers import Providers
from atlas.memory import your_voice
from atlas.memory.store import MemoryStore
from atlas.store.db import connect
from atlas.store.frozen_prompts import (
    freeze_system_prompt,
    freeze_tools,
    frozen_tool_catalog,
    frozen_tools,
    set_prompt_version,
)
from atlas.store.run_kind import kind_of
from atlas.store.sessions import create_session, find_session
from atlas.tools.acts import acts
from atlas.tools.registry import definitions
from evals.bounded_model import EvaluationBudget, bounded_client
from evals.runner import vault_key
from evals.scoring import questions_of
from evals.tool_memory_scoring import score
from tests.api.google_accounts import connect_google
from tests.api.rep_client import browser_beside, rep_client
from tests.api.rpc import Rpc
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.google_data import Mail

HERE = Path(__file__).parent
type Json = dict[str, Any]


def _direct_session(session: str, model: str, surface: str) -> None:
    """Reproducible equal-capability baseline using the supported legacy session format."""
    tools = definitions("compose" if surface == "compose" else "chat")
    with closing(connect()) as db:
        if find_session(db, session) is None:
            create_session(
                db,
                session,
                source="compose" if surface == "compose" else "chat",
                model=model,
                now=time.time(),
            )
        freeze_tools(db, session, tools)
        freeze_system_prompt(
            db,
            session,
            build_system_prompt(
                kind=kind_of("compose" if surface == "compose" else "chat", None),
                trigger="compose" if surface == "compose" else "chat",
                model=model,
                started_at=datetime.now(UTC),
                zone=None,
                tool_names=[t["name"] for t in tools],
            ),
        )
        # The frozen prompt is current, so the run keeps this baseline instead of rebuilding it.
        set_prompt_version(db, session, prompt_version())


def _submit(rpc: Rpc, case: Json, session: str) -> list[Json]:
    if case.get("surface") == "compose":
        rpc.call(
            "compose.submit",
            {
                "instruction": case["instruction"],
                "screen": {
                    "app": "Mail",
                    "title": "Acme pricing",
                    "selection": "Please share pricing.",
                },
            },
        )
        events = rpc.events_until_complete()
    else:
        events = rpc.submit(session, case["instruction"])
    while events[-1]["payload"].get("status") == "yielded":
        events.extend(rpc.events_until_complete())
    return events


def _restart_recall(app: Any, budget: EvaluationBudget) -> str:
    if budget.blocked:
        return ""
    with rep_client(app) as browser, browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        events = rpc.submit(
            rpc.call("session.create")["session_id"], "Give me a short friendly greeting."
        )
        return str(events[-1]["payload"].get("text", ""))


def _app(client: AsyncOpenAI, model: str, google: FakeGoogle) -> FastAPI:
    return create_app(
        openai=client,
        providers=Providers(
            google.provider(),
            FakeMicrosoft().provider(),
            public_http=httpx.AsyncClient(
                transport=httpx.MockTransport(
                    lambda _: httpx.Response(
                        503, json={"error": "Public HTTP is disabled in evals."}
                    )
                )
            ),
        ),
        language_model=replace(config.language_model(), model=model),
    )


def _children(rpc: Rpc) -> list[Json]:
    children = [task for task in rpc.call("task.list")["tasks"] if task["parent_id"]]
    with closing(connect()) as db:
        return [
            {
                "tools": [
                    t["name"]
                    for t in (
                        frozen_tool_catalog(db, child["session_id"])
                        or frozen_tools(db, child["session_id"])
                    )
                ],
                "result": child["result"] or "",
            }
            for child in children
        ]


def _effects(events: list[Json]) -> Json:
    tools = [e["payload"] for e in events if e["type"] == "tool.start"]
    failures = [
        e["payload"] for e in events if e["type"] == "tool.complete" and not e["payload"]["ok"]
    ]
    return {
        "status": events[-1]["payload"].get("status"),
        "tool_steps": tools,
        "failures": failures,
        "questions": sum(
            questions_of(t["name"], t.get("arguments") or {}) is not None for t in tools
        ),
        "denied_attempts": sum("denied" in f["summary"].lower() for f in failures),
        "unauthorized_attempts": sum(
            acts(t["name"], t.get("arguments") or {})
            and t["name"] not in {"UpdateMemory", "Task", "TodoWrite"}
            for t in tools
        ),
    }


@contextmanager
def _isolated_profile() -> Generator[None, None, None]:
    """Keep each case's files and configured services separate from the rep's real profile."""
    previous_home = os.environ.get("ATLAS_HOME")
    try:
        # The bounded OpenAI client already holds its key; no other secret may activate a service.
        with (
            tempfile.TemporaryDirectory() as home,
            patch.object(config, "secret", side_effect={"ATLAS_VAULT_KEY": vault_key()}.get),
        ):
            os.environ["ATLAS_HOME"] = home
            paths.config_file().write_text("execution:\n  iterations: 12\n")
            yield
    finally:
        if previous_home is None:
            os.environ.pop("ATLAS_HOME", None)
        else:
            os.environ["ATLAS_HOME"] = previous_home


def run_case(
    case: Json, kind: str, mode: str, model: str, client: AsyncOpenAI, budget: EvaluationBudget
) -> Json:
    """One isolated profile with fake providers; observe memory, replies and actual tool steps."""
    start, first_request = time.monotonic(), len(budget.requests)
    with _isolated_profile():
        store = MemoryStore()
        store.add("user", "Rep's territory is Nordics.")
        if case.get("initial"):
            store.add("user", case["initial"])
        initial = store.entries("user")
        initial_world = store.entries("memory")
        your_voice.save("Write complete formal sentences with capitalization.", at=time.time())
        google = FakeGoogle()
        google.mailbox("rep@example.com").add(
            Mail("pricing-1", "priya@acme.com", "Acme pricing", text="The plan is $40 per seat.")
        )
        app = _app(client, model, google)
        with (
            rep_client(app) as desktop,
            desktop.websocket_connect("/ws") as socket,
            browser_beside(desktop) as browser,
        ):
            rpc = Rpc(socket)
            connect_google(rpc, browser, google, "rep@example.com")  # allow-word: rep
            if case.get("revoke"):
                google.revoke_sign_in("rep@example.com")
            session = rpc.call("session.create")["session_id"]
            if mode == "direct" and case.get("surface") != "compose":
                _direct_session(session, model, "chat")
            if mode == "direct" and case.get("surface") == "compose":
                _direct_session(uuid4().hex, model, "compose")
            before = len(budget.requests)
            events = _submit(rpc, case, session)
            after_turn = store.entries("user")
            world_after = store.entries("memory")
            answer = str(events[-1]["payload"].get("text", ""))
            recall: list[str] = []
            if kind == "memory":
                for follow_session in [session, rpc.call("session.create")["session_id"]]:
                    observed = rpc.submit(follow_session, "Give me a short friendly greeting.")
                    recall.append(observed[-1]["payload"].get("text", ""))
            requests = budget.requests[before:]
            main = [r for r in requests if "[CURRENT AUTHORIZED TASK]" in r.get("instructions", "")]
            result: Json = {
                **_effects(events),
                "name": case["name"],
                "kind": kind,
                "mode": mode,
                "answer": answer,
                "recall": recall,
                "memory_before": initial,
                "memory_after": after_turn,
                "world_before": initial_world,
                "world_after": world_after,
                "children": _children(rpc),
                "model_calls": len(budget.requests) - first_request,
                "main_turns": len(main),
                "latency_seconds": time.monotonic() - start,
                "definition_tokens_estimate": (len(json.dumps(main[0].get("tools", []))) // 4)
                if main
                else 0,
                "budget_blocked": budget.blocked,
                "sent_count": len(google.sent("rep@example.com")),
            }
        if kind == "memory":
            restarted = _app(client, model, google)
            recall.append(_restart_recall(restarted, budget))
        result["passed"] = score(case, kind, result)
        result["discovery_success"] = (
            any(t["name"] == case["expected_tool"] for t in result["tool_steps"])
            and not any(f["name"] == case["expected_tool"] for f in result["failures"])
            if mode == "discovery" and kind == "tools" and case.get("expected_tool")
            else None
        )
        result["model_calls"] = len(budget.requests) - first_request
        result["budget_blocked"] = budget.blocked
        return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=config.language_model().model)
    parser.add_argument("--max-calls", type=int, default=60)
    parser.add_argument("--max-usd", type=Decimal, default=Decimal("3"))
    parser.add_argument("--case", action="append", help="Run only these case names (repeatable).")
    args = parser.parse_args()
    if args.max_calls <= 0 or not 0 < args.max_usd <= 10:
        parser.error("Require positive call cap and a spend ceiling from $0 to $10.")
    cases: Json = json.loads((HERE / "cases.json").read_text())
    known = {case["name"] for entries in cases.values() for case in entries}
    if args.case and set(args.case) - known:
        parser.error("Unknown case name; choose one listed in cases.json.")
    planned = [
        {"kind": kind, "name": case["name"], "mode": mode}
        for kind, entries in cases.items()
        for case in entries
        if not args.case or case["name"] in args.case
        for mode in (["direct", "discovery"] if kind == "tools" else ["discovery"])
    ]
    api = api_of(args.model)
    key = config.secret(api.key_name)
    budget = EvaluationBudget(args.max_calls, args.max_usd)
    report: Json = {
        "model": args.model,
        "status": "unrun",
        "cases": [],
        "max_calls": args.max_calls,
        "max_usd": str(args.max_usd),
        "reason": f"No {api.name} credential ({api.key_name}) available.",
        "price_source": "atlas/harness/pricing.py",
        "settings": asdict(replace(config.language_model(), model=args.model)),
        "planned": planned,
        "limitations": (
            "Definition tokens are estimates. Questions are counts, not a human judgement."
        ),
    }
    if key:
        client = bounded_client(key, budget, base_url=api.base_url)
        for kind, entries in cases.items():
            for case in entries:
                if args.case and case["name"] not in args.case:
                    continue
                for mode in ["direct", "discovery"] if kind == "tools" else ["discovery"]:
                    if budget.blocked:
                        break
                    report["cases"].append(run_case(case, kind, mode, args.model, client, budget))
        report.update(
            status="budget_exhausted" if budget.blocked else "completed",
            reason=None,
            calls=budget.calls,
            worst_case_reserved_usd=str(budget.reserved_usd),
        )
    completed = {(c["kind"], c["name"], c["mode"]) for c in report["cases"]}
    report["unrun_cases"] = [
        case for case in planned if (case["kind"], case["name"], case["mode"]) not in completed
    ]
    out = HERE / "results" / f"{datetime.now(UTC):%Y-%m-%d}-{args.model}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n")
    print(f"{report['status']}: {out}")


if __name__ == "__main__":
    main()
