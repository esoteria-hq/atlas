"""Does a chat load the skill a request needs before it does the work? Each case sends one request
to a real model with the user's chat prompt and tools exactly as Atlas builds them, answers its
`Skill` calls from the real catalog and its reads as a fresh profile would (nothing found), and
stops at its first work step (`scoring.score`)."""

import argparse
import asyncio
import json
import time
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast
from zoneinfo import ZoneInfo

from openai import AsyncOpenAI

from atlas import config
from atlas.harness import guide_reminders
from atlas.harness.loop import RUN_ANSWER_TOKENS
from atlas.harness.openai_transport import ModelRequest, OpenAITransport, client_from_config
from atlas.harness.pricing import price_of
from atlas.harness.prompt import build_system_prompt
from atlas.sales_apps import every_app
from atlas.skills import catalog
from atlas.store.connections import PROVIDER_NAMES
from atlas.store.run_kind import kind_of
from atlas.store.sessions import Message, StoredNote
from atlas.tools.registry import assemble_tools, capability_names, concrete_call, namespace_of
from atlas.tools.skill_guides import ANY_APP, connector_guides
from atlas.tools.skills import OWN_NOTES, instructions_of, matches
from evals.runner import WEAKER_MODEL
from evals.skill_picking.scoring import (
    DISCOVERY,
    READS,
    STATUS,
    is_work,
    loaded_skills,
    score,
    summary,
)

type Json = dict[str, Any]
HERE = Path(__file__).parent
BUSY_APPS = ("slack", "notion", "hubspot", "twilio", "glean", "ramp", "atlassian", "figma")
SETUPS = ("quiet", "busy")
MAX_CALLS = 10
ATTEMPTS = 3
NOTHING_FOUND = json.dumps({"results": [], "message": "Nothing found."})
MAIL_AND_CALENDAR = frozenset({"SearchEmailThreads", "ReadEmailThread", "ListCalendarEvents"})
MAIL_AND_CALENDAR_APPS = frozenset({"google", "microsoft"})
STARTED = datetime(2026, 11, 5, 15, tzinfo=UTC)
ZONE = ZoneInfo("America/New_York")


def connected(case: Json, setup: str) -> frozenset[str]:
    own: list[str] = case.get("connected", [])
    providers = {*own, *(BUSY_APPS if setup == "busy" else ())}
    shared = {app.id for app in every_app()}
    names: set[str] = providers | ({"sales_apis"} if providers & shared else set())
    return frozenset(names | ({ANY_APP} if names else set()))


def chat_request(
    model: str, apps: frozenset[str], *, cloud_computer: bool = False
) -> tuple[str, list[Json]]:
    tools, catalog_tools = assemble_tools("chat")
    prompt = build_system_prompt(
        kind=kind_of("chat", None),
        trigger="chat",
        model=model,
        started_at=STARTED,
        zone=ZONE,
        tool_names=capability_names(tools, catalog_tools),
        connected=apps,
        cloud_computer=cloud_computer,
    )
    return prompt, tools


def discovered(case: Json) -> str:
    apps = set(case.get("connected", []))
    guides = {app: guide for guide, app in connector_guides().items() if app in apps}
    result: Json = {"tools": [], "usage_guides": guides} if guides else {"tools": []}
    if len(guides) == 1:
        result["usage_guide"] = next(iter(guides.values()))
    return json.dumps(result)


def skill_result(arguments: Json) -> str:
    skills = catalog.catalog(frozenset({"Skill"}))
    if isinstance(arguments.get("query"), str):
        return json.dumps({"matches": matches(arguments["query"], skills)})
    name = str(arguments.get("name", ""))
    try:
        content = instructions_of(name)
        version = catalog.resolve(name, None).version
    except (ValueError, OSError) as error:
        return json.dumps({"error": str(error), "matches": matches(name, skills)})
    return json.dumps({"name": name, "version": version, "content": content, "note": OWN_NOTES})


def status(case: Json) -> str:
    own: list[str] = case.get("connected", [])
    return json.dumps({"connected": [PROVIDER_NAMES.get(app, app) for app in own]})


def called_apps(case: Json, name: str, arguments: Json) -> list[str]:
    own: list[str] = case.get("connected", [])
    if name in MAIL_AND_CALENDAR:
        return [app for app in own if app in MAIL_AND_CALENDAR_APPS]
    named = arguments.get("app")
    if isinstance(named, str):
        return [app for app in own if app == named.casefold()]
    namespace = arguments.get("namespace") if name == "CallDynamicTool" else namespace_of(name)
    return [app for app in own if app == namespace]


def guides_of(apps: list[str]) -> dict[str, str]:
    return {
        PROVIDER_NAMES.get(app, app): guide
        for guide, app in connector_guides().items()
        if app in apps
    }


async def run_case(
    model: str, case: Json, setup: str, *, client: AsyncOpenAI | None, reminds: bool = True
) -> Json:
    """One case in one setup: the model's steps until its first work step, scored."""
    prompt, tools = chat_request(
        model, connected(case, setup), cloud_computer=case.get("cloud_computer", False)
    )
    transport = OpenAITransport(client, model=model, profile="eval-skill-picking")
    effort = config.language_model().effort.run
    history = [Message("user", case["request"])]
    steps: list[tuple[str, Json]] = []
    app_calls = 0
    through: int | None = None
    cost = 0.0
    for _ in range(MAX_CALLS):
        reply = await transport.reply(
            ModelRequest(
                prompt,
                history,
                effort,
                RUN_ANSWER_TOKENS,
                tools,
                cache_scope=f"skill-picking-{setup}",
                runs_own=False,
            )
        )
        cost += _cost(model, reply.usage)
        history.append(reply.message())
        if not reply.tool_calls:
            break
        ended = False
        reached: list[str] = []
        for call in reply.tool_calls:
            name, text = concrete_call(call.name, call.arguments)
            arguments = _arguments(text)
            steps.append((name, arguments))
            apps = called_apps(case, name, arguments)
            if name == "Skill":
                output = skill_result(arguments)
            elif name in READS:
                output = NOTHING_FOUND
            elif name in DISCOVERY:
                output = discovered(case)
            elif name in STATUS:
                output = status(case)
            elif apps and not app_calls:
                through = len(steps) - 1
                output = NOTHING_FOUND
            elif is_work(name, arguments):
                ended = True
                break
            else:
                output = json.dumps({"sent": True} if name == "SendToUser" else {"ok": True})
            if apps and name not in DISCOVERY | STATUS:
                app_calls += 1
                reached += apps
            history.append(Message("tool", output, tool_call_id=call.call_id, tool_name=call.name))
        if ended:
            break
        if reminds and reached:
            news = guide_reminders.due(guides_of(reached), loaded_skills(steps))
            history[-1] = replace(history[-1], notes=tuple(StoredNote(news=line) for line in news))
    strict = score(case, steps)
    to_the_end = score(case, [step for at, step in enumerate(steps) if at != through])
    return _row(
        case,
        setup,
        **to_the_end | {"passed": strict["passed"], "first_passed": strict["first_passed"]},
        guided=to_the_end["passed"],
        steps=[f"{name} {json.dumps(arguments)[:240]}" for name, arguments in steps],
        usd=round(cost, 5),
    )


def _row(case: Json, setup: str, **result: Any) -> Json:
    return {
        "id": case["id"],
        "group": case["group"],
        "setup": setup,
        "expected": case["expected"],
        **result,
    }


def _arguments(text: str) -> Json:
    try:
        value: Any = json.loads(text or "{}")
    except ValueError:
        return {}
    return cast(Json, value) if isinstance(value, dict) else {}


def _cost(model: str, usage: Any) -> float:
    price = price_of(model)
    fresh = max(usage.input_tokens - usage.cached_tokens, 0)
    return (
        float(
            fresh * price.input
            + usage.cached_tokens * price.cached
            + usage.output_tokens * price.output
        )
        / 1_000_000
    )


async def _run_all(
    model: str, cases: list[Json], setups: list[str], workers: int, *, reminds: bool = True
) -> list[Json]:
    client = client_from_config(model)
    if client is None:
        raise SystemExit(f"No key for {model}: export its API key first.")
    gate = asyncio.Semaphore(workers)

    async def one(case: Json, setup: str) -> Json:
        async with gate:
            failed = ""
            for _ in range(ATTEMPTS):
                try:
                    return await run_case(model, case, setup, client=client, reminds=reminds)
                except Exception as error:  # noqa: BLE001 - a failed call is tried again, then reported
                    failed = str(error)[:300]
            return _row(
                case,
                setup,
                **score(case, []),
                guided=False,
                error=failed,
                steps=[],
                usd=0.0,
            ) | {"stopped_on": "error"}

    return await asyncio.gather(*(one(case, setup) for case in cases for setup in setups))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", action="append", dest="models")
    parser.add_argument("--case", action="append", dest="cases")
    parser.add_argument("--group", action="append", dest="groups")
    parser.add_argument("--setup", action="append", dest="setups", choices=SETUPS)
    parser.add_argument("--label", required=True, help="names the results file, e.g. baseline")
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument(
        "--without-guide-reminder",
        action="store_true",
        help="an app's first call carries no reminder to load its guide, to measure what it adds",
    )
    args = parser.parse_args()
    cases = json.loads((HERE / "cases.json").read_text())["cases"]
    if args.cases:
        cases = [case for case in cases if case["id"] in args.cases]
    if args.groups:
        cases = [case for case in cases if case["group"] in args.groups]
    for model in args.models or [config.language_model().model, WEAKER_MODEL]:
        started = time.monotonic()
        reminds = not args.without_guide_reminder
        results = asyncio.run(
            _run_all(model, cases, args.setups or list(SETUPS), args.workers, reminds=reminds)
        )
        report = {
            "model": model,
            "label": args.label,
            "guide_reminder": reminds,
            "run_at": datetime.now(UTC).isoformat(),
            "seconds": round(time.monotonic() - started),
            "usd": round(sum(row["usd"] for row in results), 4),
            **summary(results),
            "cases": results,
        }
        out = HERE / "results" / f"{datetime.now(UTC):%Y-%m-%d}-{args.label}-{model}.json"
        out.parent.mkdir(exist_ok=True)
        out.write_text(json.dumps(report, indent=2) + "\n")
        print(f"{model} {args.label}: {report['overall']} {report['by_setup']} -> {out.name}")


if __name__ == "__main__":
    main()
