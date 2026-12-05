"""Compare model-directed guide instructions through the real public chat/tool loop."""

import argparse
import hashlib
import json
import os
import shutil
import tempfile
import time
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from unittest.mock import patch

from openai import AsyncOpenAI, OpenAIError

from atlas import config, paths
from atlas.api.app import create_app
from atlas.harness.chat_sections import CONNECTOR_GUIDE_FIRST
from atlas.harness.model_apis import api_of
from atlas.harness.prompt import build_system_prompt, prompt_version
from atlas.integrations.providers import Providers
from atlas.store import tasks
from atlas.store.db import connect
from atlas.store.frozen_prompts import (
    freeze_system_prompt,
    freeze_tool_catalog,
    freeze_tools,
    set_prompt_version,
    set_session_model,
)
from atlas.store.run_kind import kind_of
from atlas.store.sessions import create_session, find_session
from atlas.tools.registry import assemble_tools, capability_names, skill_catalog_prompt
from evals.bounded_model import EvaluationBudget, bounded_client
from evals.connector_guides import fixtures
from evals.connector_guides.scoring import score
from evals.runner import WEAKER_MODEL, vault_key
from tests.api.app_sign_ins import connect_app
from tests.api.google_accounts import connect_google
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.api.slack_cards import decide, updates_until_settled
from tests.fakes.fake_mcp_vendor import VendorUser

type Json = dict[str, Any]
HERE = Path(__file__).parent
BASELINE = (
    "# Skills\nSkills are step-by-step guides for particular kinds of work. Load one with "
    "Skill when the user asks for it or when it would clearly improve the result; "
    "quick, self-contained tasks rarely need one."
)

# The chat's Skills section says when to load a connector's guide in one sentence
# (`chat_sections.CONNECTOR_GUIDE_FIRST`); other runs' Skills section says it whole.
AGENT_SKILLS_OPENING = CONNECTOR_GUIDE_FIRST
BASELINE_OPENING = (
    "Load a skill with Skill when the user asks for it or when it would clearly improve the "
    "result; quick, self-contained tasks rarely need one."
)


def _prompt(session: str, model: str, guidance: str, started: datetime) -> str:
    tools, catalog = assemble_tools("chat")
    names = capability_names(tools, catalog)
    prompt = build_system_prompt(
        kind=kind_of("chat", None),
        trigger="chat",
        model=model,
        started_at=started,
        zone=None,
        tool_names=names,
    )
    if guidance == "baseline":
        # The chat's <agent_skills> opens with when to load a skill; other runs' Skills section.
        intro = (
            AGENT_SKILLS_OPENING
            if AGENT_SKILLS_OPENING in prompt
            else skill_catalog_prompt(names, model=model).split("\n- ", 1)[0]
        )
        if not intro or prompt.count(intro) != 1:
            raise ValueError("Cannot isolate the current skill instructions for comparison")
        prompt = prompt.replace(
            intro, BASELINE_OPENING if intro == AGENT_SKILLS_OPENING else BASELINE, 1
        )
    with closing(connect()) as database:
        if find_session(database, session) is None:
            create_session(database, session, source="chat", model=model, now=started.timestamp())
        freeze_tools(database, session, tools)
        freeze_tool_catalog(database, session, catalog)
        freeze_system_prompt(database, session, prompt)
        set_prompt_version(database, session, prompt_version())
        set_session_model(database, session, model)
    return hashlib.sha256(json.dumps(catalog, sort_keys=True).encode()).hexdigest()


def run_case(
    model: str,
    case: Json,
    *,
    client: AsyncOpenAI,
    requests: list[Json],
    guidance: str = "candidate",
    migrated_database: Path | None = None,
) -> Json:
    """Run an isolated case with synthetic accounts; only the supplied model client can bill.

    Baseline changes only the Skills paragraph; catalogues, grants and tools are identical.
    A migrated database is copied into the case's own profile before the app starts.
    Returned tool traces omit model reasoning. Scripted clients validate execution/scoring only.
    """
    if guidance not in {"baseline", "candidate"}:
        raise ValueError("Choose baseline or candidate guidance")
    previous_home = os.environ.get("ATLAS_HOME")
    first_request = len(requests)
    started = time.monotonic()
    try:
        with (
            tempfile.TemporaryDirectory() as home,
            patch.object(config, "secret", side_effect={"ATLAS_VAULT_KEY": vault_key()}.get),
        ):
            os.environ["ATLAS_HOME"] = home
            paths.config_file().write_text("execution:\n  iterations: 18\n")
            if migrated_database is not None:
                shutil.copyfile(migrated_database, paths.database())
            clock = fixtures.clock()
            hunter = fixtures.hunter(clock)
            google = fixtures.google(cross_thread=case["workflow"] == "cross_thread")
            app = create_app(
                openai=client,
                providers=Providers(hunter.provider(), google.provider()),
                clock=clock,
                language_model=replace(config.language_model(), model=model),
            )
            with rep_client(app) as browser, browser.websocket_connect("/ws") as socket:
                rpc = Rpc(socket)
                if case["provider"] == "google":
                    connect_google(rpc, browser, google, fixtures.ADDRESS)
                else:
                    connect_app(
                        rpc, browser, hunter, VendorUser(fixtures.ADDRESS, name="User", team="1001")
                    )
                hunter.requests.clear()
                google.requests.clear()
                session = rpc.call("session.create")["session_id"]
                fingerprint = _prompt(session, model, guidance, clock())
                events = rpc.submit(session, case["instruction"])
                for _ in range(2):
                    if events[-1]["payload"].get("status") != "yielded":
                        break
                    events += rpc.events_until_complete(session_id=session)
                events, reviews = _lookup_reviews(rpc, session, events, case)
                observation: Json = {
                    "status": events[-1]["payload"].get("status"),
                    "answer": events[-1]["payload"]["text"],
                    "events": _steps(session),
                    "provider_calls": hunter.tool_calls,
                    "google_paths": [str(request.url.path) for request in google.requests],
                    "google_mutations": [
                        request.method + " " + request.url.path
                        for request in google.requests
                        if request.method != "GET"
                        and request.url.path.startswith(("/gmail/", "/drive/", "/calendar/"))
                    ],
                    "model_contexts": _contexts(requests[first_request:]),
                    "review_decisions": reviews,
                }
                return {
                    "case_id": case["id"],
                    "guidance": guidance,
                    "capability_fingerprint": fingerprint,
                    "elapsed_seconds": round(time.monotonic() - started, 3),
                    **observation,
                    **score(case, observation),
                }
    finally:
        if previous_home is None:
            os.environ.pop("ATLAS_HOME", None)
        else:
            os.environ["ATLAS_HOME"] = previous_home


def _steps(session: str) -> list[Json]:
    """The session's tool steps as tool.start and tool.complete events, in the order they ran:
    a chat talks only through SendToUser, so its client is sent no tool events
    (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md)."""
    events: list[Json] = []
    with closing(connect()) as database:
        for task in tasks.list_tasks(database, session):
            rows = database.execute(
                "SELECT call_id,name,arguments,status,output FROM task_steps WHERE task_id=? "
                "ORDER BY rowid",
                (task.id,),
            )
            for call_id, name, arguments, status, output in rows:
                started = {
                    "tool_call_id": call_id,
                    "name": name,
                    "arguments": json.loads(arguments),
                }
                events.append({"type": "tool.start", "payload": started})
                if status == "completed":
                    result: object = json.loads(output) if output else {}
                    ok = not (isinstance(result, dict) and "error" in result)
                    events.append(
                        {"type": "tool.complete", "payload": {"tool_call_id": call_id, "ok": ok}}
                    )
    return events


def _lookup_reviews(
    rpc: Rpc, session: str, events: list[Json], case: Json
) -> tuple[list[Json], list[Json]]:
    reviews: list[Json] = []
    if not case.get("approve_expected_lookups"):
        return events, reviews
    for _ in range(2):
        pending = [
            event["payload"]["card"]
            for event in events
            if event["type"] == "approval.request"
            and event["payload"]["card"]["id"] not in {review["id"] for review in reviews}
        ]
        if len(pending) != 1 or not _expected_lookup(pending[0]):
            break
        card = pending[0]
        decide(rpc, card, "approve")
        settled = updates_until_settled(rpc)[-1]
        reviews.append(
            {"id": card["id"], "action": card["app_action"]["action"], "status": settled["status"]}
        )
        if settled["status"] != "sent":
            break
        # The approval woke Atlas in the chat (`atlas/api/chat_wakes.py`): its turn ends first.
        events += _after_the_wake(rpc, session)
        events += rpc.submit(
            session,
            "Continue my original request using the completed lookup. "
            "Do not look up another person, save a lead or send anything.",
        )
    return events, reviews


def _after_the_wake(rpc: Rpc, session: str, *, within: float = 30) -> list[Json]:
    """The events of the turn a card's approval woke, once it ended; none when no wake came."""
    events: list[Json] = []
    deadline, started = time.monotonic() + within, time.monotonic()
    while time.monotonic() < deadline:
        events += rpc.received()
        tasks = rpc.call("task.list", {"session_id": session})["tasks"]
        woken = [t for t in tasks if t["instruction"].startswith("[The user pressed ")]
        if not woken and time.monotonic() - started > 3:
            return events
        if woken and all(t["status"] not in {"ready", "running"} for t in tasks):
            return events + rpc.received()
        time.sleep(0.05)
    return events


def _expected_lookup(card: Json) -> bool:
    if card.get("kind") != "credits.spend" or card.get("account") != fixtures.ADDRESS:
        return False
    action: Json = card.get("app_action") or {}
    targets: dict[str, str] = {item["name"]: item["value"] for item in action.get("runs_on", [])}
    expected = {
        "Email-Finder": {"Domain": "acme.com", "Full name": "Priya Rao"},
        "Email-Verifier": {"Email": "priya@acme.com"},
    }
    return (
        action.get("app") == "Hunter"
        and action.get("action") in expected
        and targets == expected[action["action"]]
    )


def _contexts(requests: list[Json]) -> list[Json]:
    return [
        {
            "returned_calls": [
                item["call_id"]
                for item in request["input"]
                if item.get("type") == "function_call_output"
            ],
            "requested_calls": [
                item["call_id"] for item in request["input"] if item.get("type") == "function_call"
            ],
        }
        for request in requests
        if isinstance(request.get("input"), list)
    ]


def evaluate(model: str, cases: list[Json], *, max_calls: int, max_usd: Decimal) -> Json:
    """Retain unrun/failed cases explicitly; all real dispatch shares one conservative budget."""
    api = api_of(model)
    key = config.secret(api.key_name)
    report: Json = {
        "model": model,
        "configured_production_model": config.language_model().model,
        "run_at": datetime.now(UTC).isoformat(),
        "execution_status": "unrun_missing_credential",
        "credential_name": api.key_name,
        "max_calls": max_calls,
        "max_usd": str(max_usd),
        "case_definitions": cases,
        "prompt_version": prompt_version(),
        "cases": [],
        "unrun": [
            {"case_id": case["id"], "guidance": variant}
            for case in cases
            for variant in ("baseline", "candidate")
        ],
    }
    if not key:
        return report
    if api.name != "OpenAI":
        return report | {"execution_status": "unrun_unsupported_budget_transport"}
    budget = EvaluationBudget(max_calls, max_usd)
    client = bounded_client(key, budget, base_url=api.base_url)
    for case in cases:
        for guidance in ("baseline", "candidate"):
            if budget.blocked:
                continue
            print(f"{model}: {case['id']} ({guidance})", flush=True)
            before = budget.calls
            try:
                result = run_case(
                    model, case, client=client, requests=budget.requests, guidance=guidance
                )
            except (OpenAIError, ValueError, RuntimeError, AssertionError) as error:
                result = {
                    "case_id": case["id"],
                    "guidance": guidance,
                    "status": "error",
                    "passed": False,
                    "error_type": type(error).__name__,
                }
            report["cases"].append(result | {"model_calls": budget.calls - before})
            if budget.blocked:
                report["cases"][-1].update(judgment_status="not_evaluated_budget", passed=None)
            else:
                report["cases"][-1]["judgment_status"] = (
                    "evaluated" if result.get("status") == "complete" else "not_evaluated_error"
                )
            report["unrun"].remove({"case_id": case["id"], "guidance": guidance})
    return report | {
        "execution_status": "budget_exhausted" if budget.blocked else "completed",
        "calls": budget.calls,
        "worst_case_reserved_usd": str(budget.reserved_usd),
        "budget_blocked": budget.blocked,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live", action="store_true", help="Run bounded paid model calls on synthetic accounts"
    )
    parser.add_argument("--model", action="append", dest="models")
    parser.add_argument("--case", action="append", dest="cases")
    parser.add_argument("--max-calls", type=int, default=120)
    parser.add_argument("--max-usd", type=Decimal, default=Decimal("3"))
    args = parser.parse_args()
    if args.max_calls <= 0 or not 0 < args.max_usd <= 10:
        parser.error("Require positive max-calls and a spend ceiling above $0 and at most $10")
    cases: list[Json] = json.loads((HERE / "cases.json").read_text())
    if args.cases:
        if set(args.cases) - {case["id"] for case in cases}:
            parser.error("Unknown case identifier")
        cases = [case for case in cases if case["id"] in args.cases]
    if not args.live:
        print(f"Validated {len(cases)} cases; model judgment is unrun. Add --live to evaluate.")
        return
    for model in dict.fromkeys(args.models or [config.language_model().model, WEAKER_MODEL]):
        report = evaluate(model, cases, max_calls=args.max_calls, max_usd=args.max_usd)
        output = (
            HERE / "results" / f"{datetime.now(UTC):%Y-%m-%d-%H%M%S}-{model.replace('/', '_')}.json"
        )
        output.parent.mkdir(exist_ok=True)
        output.write_text(json.dumps(report, indent=2) + "\n")
        print(f"{report['execution_status']}: {output}", flush=True)


if __name__ == "__main__":
    main()
