"""Evaluate routing and general delegation through Atlas's authenticated public chat API."""

import argparse
import importlib.util
import json
import os
import tempfile
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from openai import AsyncOpenAI

from evals import rolodex
from evals.engine import REP_ADDRESS, Press, recorded_steps
from evals.mailbox import MAIL
from evals.runner import models, trial_switches, vault_key, write_report
from tests.api.cloud_computers import name_cloud_computer
from tests.api.google_accounts import connect_google
from tests.api.rep_client import browser_beside, rep_client
from tests.api.rpc import Rpc
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_tavily import FakeTavily

HERE = Path(__file__).parent


def run_case(model: str, case: dict[str, Any], *, openai: AsyncOpenAI | None = None) -> Press:
    """Fresh synthetic connections; only the model is billed. The task has finite limits."""
    from atlas import config, paths
    from atlas.api.app import create_app
    from atlas.integrations.providers import Providers
    from atlas.memory import your_voice
    from atlas.memory.store import MemoryStore
    from atlas.store.db import connect
    from atlas.store.rolodex_pages import Change, write

    previous_home = os.environ.get("ATLAS_HOME")
    try:
        with tempfile.TemporaryDirectory() as home:
            os.environ["ATLAS_HOME"] = home
            os.environ["ATLAS_VAULT_KEY"] = vault_key()
            paths.config_file().write_text(
                "execution:\n  task_usd: 1\n  profile_day_usd: 2\n  iterations: 12\n"
                + trial_switches()
            )
            name_cloud_computer()
            your_voice.save("Write concise factual replies.", at=datetime.now(UTC).timestamp())
            if memory := case.get("memory"):
                MemoryStore().add("memory", memory)
            if wiki := case.get("wiki"):
                # Migrated as the engine's start would, since writing a page reads what the user
                # said to forget.
                connect().close()
                slug = "-".join(wiki["name"].lower().split())
                page = (
                    f"---\nkind: person\nname: {wiki['name']}\nupdated: 2026-10-23\n---\n\n"
                    f"# {wiki['name']}\n\n{wiki['fact']}\n\nUncertainties: none.\n"
                )
                write([Change(f"people/{slug}.md", page)], by="atlas", why="eval case")
            if case.get("rolodex"):
                connect().close()
                rolodex.fill()
            google, cloud, web = FakeGoogle(), FakeCloudComputer(), FakeTavily()
            google.mailbox(REP_ADDRESS).add(*MAIL)
            cloud.page("https://portal.example/status", title="Status", snapshot="Status: Healthy")
            web.page("https://acme.com/pricing", "Current team plan: $40 a seat.")
            app = create_app(
                openai=openai,
                providers=Providers(google.provider(), FakeMicrosoft().provider()),
                cloud_computer=cloud.client(),
                web=web.client(lambda: datetime.now(UTC)),
                language_model=replace(config.language_model(), model=model),
            )
            with (
                rep_client(app) as client,
                client.websocket_connect("/ws") as socket,
                browser_beside(client) as browser,
            ):
                rpc = Rpc(socket)
                connect_google(rpc, browser, google, REP_ADDRESS)
                session = rpc.call("session.create")["session_id"]
                events = rpc.submit(session, case["instruction"])
                heard = str(events[-1]["payload"]["text"])
                return Press(recorded_steps(session) + events + _reported(rpc, session, heard))
    finally:
        if previous_home is None:
            os.environ.pop("ATLAS_HOME", None)
        else:
            os.environ["ATLAS_HOME"] = previous_home


def _reported(rpc: Rpc, session: str, heard: str, *, batches: int = 6) -> list[dict[str, Any]]:
    """The messages Subagent batches bring back: read until the rep's task no longer waits on
    them and its answer is the last reply heard. A finished task records its answer a moment
    before the reply's event arrives, so a settled task is rechecked briefly."""
    events: list[dict[str, Any]] = []
    for _ in range(batches):
        if not _more_to_hear(rpc, session, heard):
            break
        events += rpc.events_until_complete(session_id=session)
        heard = str(events[-1]["payload"]["text"])
    return events


def _more_to_hear(rpc: Rpc, session: str, heard: str) -> bool:
    [root] = [
        t for t in rpc.call("task.list", {"session_id": session})["tasks"] if not t["parent_id"]
    ]
    working = root["status"] in {"ready", "running"} or root["wait_reason"] == "children"
    return working or root["result"] != heard


def main() -> None:
    specification = importlib.util.spec_from_file_location("routing_scoring", HERE / "scoring.py")
    assert specification and specification.loader
    scoring = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(scoring)
    cases: list[dict[str, Any]] = json.loads((HERE / "cases.json").read_text())
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", action="append", dest="cases")
    if chosen := parser.parse_known_args()[0].cases:
        cases = [case for case in cases if case["name"] in chosen]
    for model in models(__doc__):
        results: list[dict[str, Any]] = []
        for case in cases:
            press = run_case(model, case)
            results.append({"name": case["name"], **scoring.verdict(case, press)})
        write_report(HERE, model, results)


if __name__ == "__main__":
    main()
