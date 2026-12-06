"""Bounded complete-chat comparisons on a real model with entirely synthetic connected sources."""

import argparse
import gzip
import importlib
import json
import os
import re
import sys
import tempfile
import time
from collections import Counter
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

HERE = Path(__file__).parent


def _profile_at(home: str) -> None:
    """The case's throwaway profile at `home`: its own Vault key, which its sign-ins are sealed
    with, India's time zone and a voice already learned."""
    from atlas import paths
    from atlas.memory import your_voice
    from evals.runner import vault_key

    os.environ["ATLAS_HOME"] = home
    os.environ["ATLAS_VAULT_KEY"] = vault_key()
    paths.config_file().write_text("timezone: Asia/Kolkata\n")
    your_voice.save("Write concise factual replies.", at=time.time())


def run_case(args: argparse.Namespace) -> dict[str, Any]:
    """Drive the public socket from request to result or an actual wait, including helper turns."""
    sys.path.insert(0, str(args.source.resolve()))
    sys.path.insert(1, str(HERE.resolve()))
    fixture = importlib.import_module("chat_initiative_fixtures")

    from atlas import config
    from atlas.api.app import create_app
    from atlas.harness.model_apis import api_of
    from atlas.harness.prompt import prompt_version
    from atlas.integrations.providers import Providers
    from evals.bounded_model import EvaluationBudget, bounded_client
    from tests.api.rep_client import browser_beside, rep_client
    from tests.api.rpc import Rpc
    from tests.fakes.fake_microsoft import FakeMicrosoft

    budget = EvaluationBudget(max_calls=args.max_calls, max_usd=Decimal(args.max_usd))
    api = api_of(config.language_model().model)
    client = bounded_client(os.environ[api.key_name], budget, base_url=api.base_url)
    google = fixture.google(args.case)
    with tempfile.TemporaryDirectory(prefix="atlas-chat-eval-") as home:
        _profile_at(home)
        web, request_count = _research(args, fixture)
        app = create_app(
            openai=client,
            providers=Providers(google.provider(), FakeMicrosoft().provider()),
            web=web,
            learn_your_voice=False,
            language_model=replace(config.language_model(), model=args.model),
            look_every=0.05,
        )
        with (
            rep_client(app) as desktop,
            desktop.websocket_connect("/ws") as socket,
            browser_beside(desktop) as browser,
        ):
            rpc = Rpc(socket)
            _ready(rpc, browser, google, fixture.ADDRESS)
            session = rpc.call("session.create")["session_id"]
            start = time.monotonic()
            rpc.call("prompt.submit", {"session_id": session, "text": fixture.PROMPTS[args.case]})
            events, task = _finish(rpc, session, start)
            history = rpc.call("session.history", {"session_id": session})["messages"]
            family = rpc.call("task.list", {"task_id": task["id"]})["tasks"]
            elapsed = round(time.monotonic() - start, 3)
            answers = [
                e["payload"]["text"]
                for e in events
                if e["type"] == "message.complete" and e["payload"]["text"]
            ]
            first_research = next(
                (
                    e["elapsed"]
                    for e in events
                    if e["type"] == "tool.complete"
                    and e["payload"]["ok"]
                    and e["payload"]["name"] in {"WebSearch", "WebFetch"}
                ),
                None,
            )
            first_useful = _first_source(events)
            visible = [p["text"] for m in history for p in m["parts"] if p["kind"] == "text"]
            return {
                "label": args.label,
                "case": args.case,
                "provenance": (
                    "live model; synthetic Google; actual public research"
                    if args.public_web
                    else "live model; synthetic Google and research; no private profile data"
                ),
                "source": str(args.source.resolve()),
                "prompt_version": prompt_version(),
                "model": args.model,
                "reasoning": "high (unchanged repository run configuration)",
                "elapsed_seconds": elapsed,
                "first_research_seconds": first_research,
                "first_sourced_reply_seconds": first_useful,
                "status": task["status"],
                "wait_reason": task["wait_reason"],
                "answers": answers,
                "visible_texts": visible,
                "visible_words": sum(len(text.split()) for text in visible),
                "final_words": len(answers[-1].split()) if answers else 0,
                "tools": dict(
                    Counter(step["name"] for member in family for step in member["steps"])
                ),
                "helpers": [
                    {k: member[k] for k in ["status", "instruction", "result", "spent_usd"]}
                    for member in family
                    if member["parent_id"]
                ],
                "model_http_calls": budget.calls,
                "blocked_calls": budget.blocked,
                "research_requests": request_count(),
                "events": events,
                "history": history,
            }


def _ready(rpc: Any, browser: Any, google: Any, address: str) -> None:
    """Every routine off, so only the chat runs, and `address` connected at Google."""
    from tests.api.google_accounts import connect_google

    for routine in rpc.call("routine.list")["routines"]:
        if routine["enabled"]:
            rpc.call("routine.set", {"routine_id": routine["id"], "enabled": False})
    connect_google(rpc, browser, google, address)


def _research(args: argparse.Namespace, fixture: Any) -> tuple[Any, Any]:
    if args.public_web:
        from atlas.integrations.tavily import Tavily

        return Tavily(os.environ["TAVILY_API_KEY"], clock=lambda: datetime.now(UTC)), lambda: None
    os.environ["TAVILY_API_KEY"] = "synthetic-schema-key"
    research = fixture.Research(args.case)
    return research.client(lambda: datetime.now(UTC)), lambda: len(research.requests)


def _first_source(events: list[dict[str, Any]]) -> float | None:
    text = ""
    for event in events:
        if event["type"] == "message.delta" or event["type"] == "message.complete":
            text += event["payload"]["text"]
        if event["type"] == "message.retract":
            text = text.removesuffix(event["payload"]["text"])
        if re.search(r"\]\(https://[^)]+\)", text):
            return event["elapsed"]
    return None


def _finish(rpc: Any, session: str, start: float) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Observe all root replies until the task finishes or genuinely needs the user."""
    events: list[dict[str, Any]] = []
    task: dict[str, Any] = {}
    for _ in range(12):
        while True:
            event = rpc.event()
            if event.get("session_id") != session:
                continue
            events.append({**event, "elapsed": round(time.monotonic() - start, 3)})
            if event["type"] == "message.complete":
                break
        [task] = [
            t for t in rpc.call("task.list", {"session_id": session})["tasks"] if not t["parent_id"]
        ]
        if task["status"] not in {"ready", "running"} and task["wait_reason"] != "children":
            break
    return events, task


def _write_result(path: Path, result: dict[str, Any]) -> None:
    traces = path.parent / "traces"
    traces.mkdir(parents=True, exist_ok=True)
    trace = traces / f"{path.stem}.json.gz"
    trace.write_bytes(gzip.compress(json.dumps(result, separators=(",", ":")).encode(), mtime=0))
    summary = {k: v for k, v in result.items() if k not in {"events", "history"}}
    summary["trace"] = str(trace.relative_to(path.parent))
    path.write_text(json.dumps(summary, indent=2) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path.cwd())
    parser.add_argument(
        "--case", choices=["jobs", "jobs-readable", "jobs-delegated", "vc"], required=True
    )
    parser.add_argument("--label", required=True)
    parser.add_argument("--public-web", action="store_true")
    parser.add_argument("--model", default="gpt-6-luna")
    parser.add_argument("--max-calls", type=int, default=70)
    parser.add_argument("--max-usd", default="12")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.public_web and args.case != "vc":
        parser.error("Public research is currently enabled only for the VC example.")
    result = run_case(args)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    _write_result(args.output, result)
    print(
        json.dumps(
            {
                key: value
                for key, value in result.items()
                if key not in {"events", "history", "helpers"}
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
