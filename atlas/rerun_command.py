"""`atlas rerun`: an Admin sends a run's recorded model call again (`atlas.rerun`), or runs the
whole run again from its Trace (`atlas.rerun_run`), on the server, and reads both answers; the
profile is read in place and never changed."""

import argparse
import asyncio
import json
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import httpx
from openai import AsyncOpenAI

from atlas import config, paths, rerun, rerun_run, trace_profiles, trace_sets
from atlas.harness.model_apis import api_of
from atlas.harness.openai_transport import client_from_config
from atlas.integrations.langfuse import Langfuse, LangfuseUnavailable
from atlas.linear_event_setup import CommandParsers


def add_command(commands: CommandParsers) -> None:
    again = commands.add_parser(
        "rerun", help="run a run again from its Trace, or one of its model calls (Admins)"
    )
    again.add_argument("run", nargs="?", help="the run's id, as `atlas trace list` prints it")
    again.add_argument(
        "--set", dest="test_set", help="every run saved in this test set (`atlas trace save`)"
    )
    again.add_argument("--name", help="the experiment's name in Langfuse, such as a release's")
    again.add_argument(
        "--call", type=int, help="only this call, numbered as `atlas trace show` prints it"
    )
    again.add_argument(
        "--instructions", type=Path, help="a file whose words replace the call's instructions"
    )
    again.add_argument("--rep", help="this rep's profile on the server, not this profile")
    again.add_argument("--profiles-root", type=Path, default=paths.PROFILE_HOMES)


def run_command(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    trace_profiles.server_keys()
    client = client_from_config()
    if client is None:
        api = api_of(config.language_model().model)
        parser.exit(1, f"atlas rerun: no {api.name} key ({api.key_name}) to send it with\n")
    if args.test_set is not None:
        _rerun_set(args, parser, client)
        return
    if args.run is None:
        parser.exit(2, "atlas rerun: name a run, or a test set with --set\n")
    instructions = args.instructions.read_text() if args.instructions else None
    if args.call is None and instructions is not None:
        parser.exit(2, "atlas rerun: --instructions changes one call: give --call too\n")
    try:
        with trace_profiles.opened(rep=args.rep, every=False, root=args.profiles_root) as found:
            database = found[0].database
            if args.call is None:
                with tempfile.TemporaryDirectory(prefix="atlas-rerun-") as scratch:
                    home = Path(scratch) / "home"
                    whole = asyncio.run(rerun_run.whole(database, args.run, client, home=home))
                sys.stdout.write(said_whole(whole))
                return
            again = asyncio.run(
                rerun.call(
                    database,
                    args.run,
                    args.call,
                    _client_for(rerun.model_of(database, args.run, args.call), client),
                    instructions=instructions,
                )
            )
    except trace_profiles.NoProfile as missing:
        parser.exit(1, f"atlas rerun: no profile {missing}\n")
    except (rerun.NoSuchCall, rerun.NotRerunnable, rerun_run.NotRerunnable) as refused:
        parser.exit(1, f"atlas rerun: {refused}\n")
    sys.stdout.write(said(args.call, again))


def _client_for(model: str | None, configured: AsyncOpenAI) -> AsyncOpenAI:
    """The client of the API that serves `model`, the recorded call's: a Trace from before a model
    switch goes to its own model's API. The configured model's client when it names none, or one
    models.yaml no longer lists or has no key for."""
    if model is None:
        return configured
    try:
        return client_from_config(model) or configured
    except ValueError:
        return configured


def _rerun_set(
    args: argparse.Namespace, parser: argparse.ArgumentParser, client: AsyncOpenAI
) -> None:
    settings = trace_profiles.langfuse(args.rep, root=args.profiles_root)
    if settings is None:
        parser.exit(1, "atlas rerun: no Langfuse is configured for the profile\n")
    name = args.name or f"{args.test_set} {datetime.now(UTC):%Y-%m-%d %H:%M}"  # noqa: TID251 - a developer command, stamped with real time

    async def rerun_all() -> list[trace_sets.Result]:
        async with httpx.AsyncClient(timeout=30) as http:
            return await trace_sets.rerun(
                Langfuse(settings, http),
                args.test_set,
                client,
                open_profile=lambda profile: trace_profiles.one(
                    profile, root=args.profiles_root, writable=True
                ),
                name=name,
            )

    try:
        results = asyncio.run(rerun_all())
    except (trace_sets.NoSuchSet, LangfuseUnavailable) as refused:
        parser.exit(1, f"atlas rerun: {refused}\n")
    sys.stdout.write(said_set(name, results))


def said_set(name: str, results: list[trace_sets.Result]) -> str:
    """Each saved run Rerun: the same answer, another, or where it went another way."""
    lines = [f"{name}: {len(results)} run(s)"]
    for result in results:
        if result.diverged is not None:
            how = f"went another way: wanted {result.diverged.name}"
        elif result.answer == result.recorded:
            how = "answered the same"
        else:
            how = "answered differently"
        lines.append(f"{result.profile} {result.run_id}: {how}")
    return "\n".join(lines) + "\n"


def said_whole(again: rerun_run.WholeRerun) -> str:
    """Each tool call the run asked for again, whether its Trace had it, and both answers."""
    lines = [
        f"{'answered from the Trace' if step.recorded else 'NOT IN THE TRACE'}: {step.name} "
        f"{json.dumps(step.arguments, ensure_ascii=False)}"
        for step in again.steps
    ]
    if again.diverged is not None:
        lines.append("It went another way here, so the Rerun stopped.")
    lines += [
        f"ended {again.ending}, ${again.cost_usd:.4f} of model calls (yours, not the rep's)",
        f"recorded:\n{_indented(again.recorded_answer)}",
        f"now:\n{_indented(again.answer)}",
    ]
    return "\n".join(lines) + "\n"


def said(number: int, again: rerun.Rerun) -> str:
    how = "sent exactly as recorded" if again.exact else "not exact"
    if again.missing:
        how += f": {', '.join(again.missing)} left out"
    elif not again.exact:
        how += ": other instructions"
    return (
        f"call {number} ({again.kind or '?'}), {how}\n"
        f"recorded:\n{_indented(again.recorded)}\nnow:\n{_indented(again.now)}\n"
    )


def _indented(text: str) -> str:
    return "\n".join(f"    {line}" for line in text.splitlines()) or "    (empty)"
