"""Run the 96 user-story cases against Atlas's engine: one throwaway profile on the chosen
model (by default the one config/models.yaml names), every arc in order in a chat of its own,
opened by the study's setup message, each case's exact prompt sent with the synthetic source files
that changed since the arc's last case. Nothing real is connected: Google and Microsoft are the
tests' fakes with no account signed in, the cloud computer and web search are fakes too, and the
profile's spending limits bound the run. Only the model is real, and every call to it is billed."""

import argparse
import base64
import hashlib
import importlib.util
import json
import os
import tempfile
from collections.abc import Generator, Iterator
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from openai import AsyncOpenAI

from evals.engine import recorded_steps
from evals.runner import trial_switches, write_report
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_tavily import FakeTavily

type Json = dict[str, Any]

HERE = Path(__file__).parent
FIXTURES = HERE / "fixtures"
# Each task's and the whole run's ceiling, read by the engine's own spending limits.
LIMITS = "execution:\n  task_usd: 2\n  profile_day_usd: 20\n  iterations: 24\n"


def load_cases(path: Path = HERE / "cases.json") -> Json:
    """The corpus: its setup message and its 16 arcs of 6 cases each, in the order they run."""
    return json.loads(path.read_text())


def _scoring() -> Any:
    specification = importlib.util.spec_from_file_location(
        "user_stories_scoring", HERE / "scoring.py"
    )
    assert specification and specification.loader
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    return module


@contextmanager
def profile(model: str, *, openai: AsyncOpenAI | None = None) -> Generator[Rpc]:
    """A fresh Atlas on `model` with nothing real connected, through its own socket; `openai`
    stands in for the model's API (the tests' fake), else the key in the environment is used."""
    from atlas import config, paths
    from atlas.api.app import create_app
    from atlas.integrations.providers import Providers

    previous_home = os.environ.get("ATLAS_HOME")
    try:
        with tempfile.TemporaryDirectory() as home:
            os.environ["ATLAS_HOME"] = home
            paths.config_file().write_text(LIMITS + trial_switches())
            name_cloud_computer()
            app = create_app(
                openai=openai,
                run_briefs=False,
                providers=Providers(FakeGoogle().provider(), FakeMicrosoft().provider()),
                cloud_computer=FakeCloudComputer().client(),
                web=FakeTavily().client(lambda: datetime.now(UTC)),
                language_model=replace(config.language_model(), model=model),
            )
            with rep_client(app) as client, client.websocket_connect("/ws") as socket:
                rpc = Rpc(socket)
                # Only the cases are scored: a built-in brief the clock makes due would run
                # beside them and bill the suite.
                for routine in rpc.call("routine.list")["routines"]:
                    if routine["enabled"]:
                        rpc.call("routine.set", {"routine_id": routine["id"], "enabled": False})
                yield rpc
    finally:
        if previous_home is None:
            os.environ.pop("ATLAS_HOME", None)
        else:
            os.environ["ATLAS_HOME"] = previous_home


def attach(rpc: Rpc, session: str, relative: str) -> str:
    """A fixture file sent as the user attaches one in the chat, by its own name."""
    from atlas.store.message_files import media_type_of

    path = FIXTURES / relative
    content = path.read_bytes()
    file_id = rpc.call(
        "message_file.start",
        {
            "session_id": session,
            "name": path.name,
            "media_type": media_type_of(path.name, ""),
            "size": len(content),
        },
    )["file_id"]
    data = base64.b64encode(content).decode()
    rpc.call("message_file.write", {"file_id": file_id, "offset": 0, "data": data})
    digest = hashlib.sha256(content).hexdigest()
    rpc.call("message_file.finish", {"file_id": file_id, "sha256": digest})
    return file_id


def _settled(rpc: Rpc, session: str) -> list[Json]:
    """Every event of the session's turn until no task of it is ready or running: a message sent
    into a running turn, or work it handed off, can end it in a later completion."""
    events = rpc.events_until_complete(session_id=session)
    for _ in range(8):
        tasks = rpc.call("task.list", {"session_id": session})["tasks"]
        if not any(task["status"] in {"ready", "running"} for task in tasks):
            break
        events += rpc.events_until_complete(session_id=session)
    return events


def _chains(cases: list[Json]) -> Iterator[list[Json]]:
    """The cases in order, each with the ones sent while it runs (`joins_running_turn`)."""
    chain: list[Json] = []
    for case in cases:
        if chain and not case.get("joins_running_turn"):
            yield chain
            chain = []
        chain.append(case)
    if chain:
        yield chain


def run_arc(rpc: Rpc, arc: Json, setup: str, scoring: Any) -> list[Json]:
    """One arc in its own chat: the setup message, then each case; the cases sent while another
    runs join its turn and share its result."""
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": setup.format(arc=arc["id"])})
    _settled(rpc, session)
    results: list[Json] = []
    for chain in _chains(arc["cases"]):
        if chain[0].get("fresh_chat"):
            session = rpc.call("session.create")["session_id"]
        before = len(recorded_steps(session))
        for case in chain:
            files = [attach(rpc, session, name) for name in case["files"]]
            rpc.call(
                "prompt.submit",
                {"session_id": session, "text": case["exact_prompt"], "file_ids": files},
            )
        events = _settled(rpc, session)
        steps = [
            (step["payload"]["name"], step["payload"]["arguments"])
            for step in recorded_steps(session)[before:]
        ]
        turn = scoring.Turn(events, steps)
        joined = [case["id"] for case in chain]
        for case in chain:
            result = {"arc": arc["id"], **scoring.verdict(case, turn)}
            if len(chain) > 1:
                result["one_turn_with"] = [other for other in joined if other != case["id"]]
            results.append(result)
    return results


def run_suite(
    model: str,
    document: Json,
    *,
    arcs: set[str] | None = None,
    openai: AsyncOpenAI | None = None,
) -> list[Json]:
    """Every case of the chosen arcs (all by default) on `model`, in one profile, in order: later
    arcs build on what earlier ones saved (preferences, skills, routines)."""
    scoring = _scoring()
    chosen = [arc for arc in document["arcs"] if arcs is None or arc["id"] in arcs]
    with profile(model, openai=openai) as rpc:
        return [
            result for arc in chosen for result in run_arc(rpc, arc, document["setup"], scoring)
        ]


def main() -> None:
    from atlas import config

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=config.language_model().model)
    parser.add_argument("--arc", action="append", dest="arcs", help="ARC01 … ARC16; repeatable")
    parser.add_argument("--label", default="", help="added to the report's name, such as main")
    known = parser.parse_known_args()[0]
    results = run_suite(known.model, load_cases(), arcs=set(known.arcs) if known.arcs else None)
    write_report(HERE, f"{known.model}+{known.label}" if known.label else known.model, results)


if __name__ == "__main__":
    main()
