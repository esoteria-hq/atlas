"""Run the 96 user-story cases against Atlas's engine: one throwaway profile on the chosen
model (by default the one config/models.yaml names), every arc in order in a chat of its own,
opened by the study's setup message, each case's exact prompt sent with the synthetic source files
that changed since the arc's last case. Nothing real is connected: Google and Microsoft are the
tests' fakes with no account signed in, the cloud computer and web search are fakes too, and the
profile's spending limits bound the run. Only the model is real, and every call to it is billed."""

import argparse
import base64
import contextlib
import hashlib
import importlib.util
import json
import os
import tempfile
import time
from collections.abc import Generator, Iterator
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from fastapi.testclient import TestClient
from openai import AsyncOpenAI
from starlette.websockets import WebSocketDisconnect

from evals.engine import recorded_steps, routines_off
from evals.runner import task_models_file, trial_switches, vault_key, write_report
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_tavily import FakeTavily

type Json = dict[str, Any]

HERE = Path(__file__).parent
FIXTURES = HERE / "fixtures"
LIMITS = "execution:\n  task_usd: 2\n  profile_day_usd: 20\n  iterations: 24\n"
_MAX_RECONNECT_ATTEMPTS = 10
_POLL_EVERY = 0.1
_TURN_TIMEOUT = 600.0


def load_cases(path: Path = HERE / "cases.json") -> Json:
    return json.loads(path.read_text())


def _scoring() -> Any:
    specification = importlib.util.spec_from_file_location(
        "user_stories_scoring", HERE / "scoring.py"
    )
    assert specification and specification.loader
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    return module


class _RpcSession:
    """One `/ws` client that reconnects and replays missed session events after a disconnect."""

    def __init__(self, desktop: TestClient) -> None:
        self._desktop = desktop
        self._stack = contextlib.ExitStack()
        self.rpc = self._open()

    def _open(self) -> Rpc:
        return Rpc(self._stack.enter_context(self._desktop.websocket_connect("/ws")))

    def __enter__(self) -> "_RpcSession":
        return self

    def __exit__(self, *_: object) -> None:
        self._stack.close()

    def _reset(self) -> None:
        self._stack.close()
        self._stack = contextlib.ExitStack()
        self.rpc = self._open()

    def call(self, method: str, params: Json | None = None) -> Json:
        try:
            return self.rpc.call(method, params)
        except WebSocketDisconnect:
            self._reset()
            return self.rpc.call(method, params)

    def reconnect(self, session: str, epoch: str, last_seen: int) -> tuple[list[Json], bool, int]:
        self._reset()
        caught_up = self.rpc.call(
            "session.events.since",
            {"session_id": session, "epoch": epoch, "last_seen": last_seen},
        )
        events = list(caught_up.get("events") or [])
        truncated = bool(caught_up.get("truncated"))
        latest_seq = int(caught_up.get("latest_seq") or last_seen)
        return events, truncated, latest_seq


@contextmanager
def profile(model: str, *, openai: AsyncOpenAI | None = None) -> Generator[_RpcSession]:
    from atlas import config, paths
    from atlas.api.app import create_app
    from atlas.integrations.providers import Providers

    previous = {name: os.environ.get(name) for name in ("ATLAS_HOME", "ATLAS_VAULT_KEY")}
    try:
        with tempfile.TemporaryDirectory() as home, task_models_file(Path(home), model):
            os.environ["ATLAS_HOME"] = home
            os.environ["ATLAS_VAULT_KEY"] = vault_key()
            paths.config_file().write_text(LIMITS + trial_switches())
            name_cloud_computer()
            app = create_app(
                openai=openai,
                run_briefs=False,
                look_every=0.05,
                providers=Providers(FakeGoogle().provider(), FakeMicrosoft().provider()),
                cloud_computer=FakeCloudComputer().client(),
                web=FakeTavily().client(lambda: datetime.now(UTC)),
                language_model=replace(config.language_model(), model=model),
            )
            with rep_client(app) as client, _RpcSession(client) as session:
                routines_off(session.rpc)
                yield session
    finally:
        for name, value in previous.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def attach(rpc: Rpc | _RpcSession, session: str, relative: str) -> str:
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


def _collect_events(
    batch: list[Json],
    collected: list[Json],
    *,
    session: str,
    last_seen: int,
) -> int:
    for event in batch:
        if event.get("session_id") != session:
            continue
        seq = event.get("seq")
        if isinstance(seq, int):
            if seq <= last_seen:
                continue
            last_seen = seq
        collected.append(event)
    return last_seen


def _history_snapshot(client: _RpcSession, session: str) -> tuple[set[int], dict[int, str | None]]:
    try:
        messages = client.call("session.history", {"session_id": session})["messages"]
    except RpcError as exc:
        if exc.code == 4004:
            return set(), {}
        raise
    ids = {int(msg["id"]) for msg in messages}
    reactions = {
        int(msg["id"]): msg.get("reaction") for msg in messages if msg.get("role") == "user"
    }
    return ids, reactions


def _waiting_answer_tasks(client: _RpcSession, session: str) -> set[str]:
    try:
        tasks = client.call("task.list", {"session_id": session})["tasks"]
    except RpcError as exc:
        if exc.code == 4004:
            return set()
        raise
    return {
        str(task["id"])
        for task in tasks
        if task["status"] == "waiting" and task.get("wait_reason") == "answer"
    }


def _recover_truncated_events(
    client: _RpcSession,
    session: str,
    before_ids: set[int],
    before_reactions: dict[int, str | None],
    waiting_before: set[str],
    turn_steps: list[tuple[str, Json]],
) -> list[Json]:
    from atlas.store.question_steps import SEND_TO_USER, WIDGET

    recovered: list[Json] = []
    messages = client.call("session.history", {"session_id": session})["messages"]
    for msg in messages:
        msg_id = int(msg["id"])
        role = msg.get("role")
        if role == "user":
            reaction = msg.get("reaction")
            if reaction is not None and (
                msg_id not in before_ids or before_reactions.get(msg_id) != reaction
            ):
                recovered.append({"type": "message.reaction", "payload": {"emoji": reaction}})
            continue
        if role != "atlas" or msg_id in before_ids:
            continue
        sent_parts = [part for part in msg.get("parts", []) if part.get("kind") == "message"]
        if sent_parts:
            for part in sent_parts:
                recovered.append(
                    {
                        "type": "message.sent",
                        "payload": {
                            "content": str(part.get("content", "")),
                            "tool_call_id": part.get("tool_call_id"),
                        },
                    }
                )
        elif msg.get("text"):
            recovered.append(
                {
                    "type": "message.sent",
                    "payload": {"content": str(msg["text"]), "tool_call_id": None},
                }
            )
    tasks = client.call("task.list", {"session_id": session})["tasks"]
    found_questions = False
    for task in tasks:
        if (
            task["id"] not in waiting_before
            and task["status"] == "waiting"
            and task.get("wait_reason") == "answer"
        ):
            asked = client.call("task.questions", {"task_id": task["id"]})
            questions = list(asked.get("questions") or [])
            if questions:
                recovered.append({"type": "questions.asked", "payload": {"questions": questions}})
                found_questions = True
    if not found_questions:
        for name, arguments in turn_steps:
            if name == SEND_TO_USER and arguments.get("type") == WIDGET:
                widget = arguments.get("widget")
                if isinstance(widget, dict):
                    prompt = cast(Json, widget).get("prompt")
                    if prompt:
                        recovered.append(
                            {
                                "type": "questions.asked",
                                "payload": {"questions": [{"question": str(prompt)}]},
                            }
                        )
    return recovered


def _settled(
    client: _RpcSession,
    session: str,
    *,
    epoch: str,
    last_seen: int,
    every: float = _POLL_EVERY,
    turn_timeout: float = _TURN_TIMEOUT,
) -> tuple[list[Json], int, bool, bool]:
    collected: list[Json] = []
    deadline = time.monotonic() + turn_timeout
    quiet = 0
    saw_truncated = False
    timed_out = False
    needs_reconnect = False
    consecutive_disconnects = 0
    while True:
        try:
            if needs_reconnect:
                replayed, truncated, latest_seq = client.reconnect(session, epoch, last_seen)
                last_seen = _collect_events(
                    replayed, collected, session=session, last_seen=last_seen
                )
                if truncated:
                    saw_truncated = True
                    last_seen = max(last_seen, latest_seq)
                needs_reconnect = False
            batch = client.rpc.received()
            last_seen = _collect_events(batch, collected, session=session, last_seen=last_seen)
            tasks = client.rpc.call("task.list", {"session_id": session})["tasks"]
            working = any(task["status"] in {"ready", "running"} for task in tasks)
            has_complete = any(event["type"] == "message.complete" for event in collected)
            consecutive_disconnects = 0
        except WebSocketDisconnect:
            consecutive_disconnects += 1
            if consecutive_disconnects > _MAX_RECONNECT_ATTEMPTS:
                raise
            if time.monotonic() >= deadline:
                timed_out = True
                break
            needs_reconnect = True
            quiet = 0
            time.sleep(min(every, 0.05))
            continue
        if not working and not batch and (has_complete or saw_truncated or quiet >= 2):
            quiet += 1
            if quiet >= 2:
                break
        elif not working and not batch and tasks:
            quiet += 1
        else:
            quiet = 0
        if time.monotonic() >= deadline:
            timed_out = True
            break
        time.sleep(every)
    return collected, last_seen, saw_truncated, timed_out


def _chains(cases: list[Json]) -> Iterator[list[Json]]:
    chain: list[Json] = []
    for case in cases:
        if chain and not case.get("joins_running_turn"):
            yield chain
            chain = []
        chain.append(case)
    if chain:
        yield chain


def _new_session(client: _RpcSession) -> tuple[str, str, int]:
    created = client.call("session.create")
    return str(created["session_id"]), str(created["epoch"]), 0


def _submit_with_reconnect(
    client: _RpcSession, session: str, epoch: str, last_seen: int, payload: Json
) -> int:
    try:
        client.rpc.call("prompt.submit", payload)
        return last_seen
    except WebSocketDisconnect:
        _, _, latest_seq = client.reconnect(session, epoch, last_seen)
        client.rpc.call("prompt.submit", payload)
        return max(last_seen, latest_seq)


def run_arc(
    client: _RpcSession,
    arc: Json,
    setup: str,
    scoring: Any,
    *,
    limit: int | None = None,
) -> list[Json]:
    session, epoch, last_seen = _new_session(client)
    last_seen = _submit_with_reconnect(
        client,
        session,
        epoch,
        last_seen,
        {"session_id": session, "text": setup.format(arc=arc["id"])},
    )
    _, last_seen, _, _ = _settled(client, session, epoch=epoch, last_seen=last_seen)
    results: list[Json] = []
    cases = arc["cases"][:limit] if limit is not None else arc["cases"]
    for chain in _chains(cases):
        if chain[0].get("fresh_chat"):
            session, epoch, last_seen = _new_session(client)
        before_ids, before_reactions = _history_snapshot(client, session)
        waiting_before = _waiting_answer_tasks(client, session)
        before = len(recorded_steps(session))
        for case in chain:
            files = [attach(client, session, name) for name in case["files"]]
            last_seen = _submit_with_reconnect(
                client,
                session,
                epoch,
                last_seen,
                {"session_id": session, "text": case["exact_prompt"], "file_ids": files},
            )
        events, last_seen, saw_truncated, timed_out = _settled(
            client, session, epoch=epoch, last_seen=last_seen
        )
        steps = [
            (step["payload"]["name"], step["payload"]["arguments"])
            for step in recorded_steps(session)[before:]
        ]
        if saw_truncated:
            recovered = _recover_truncated_events(
                client, session, before_ids, before_reactions, waiting_before, steps
            )
            if recovered:
                events = [
                    event
                    for event in events
                    if event["type"] not in {"message.sent", "questions.asked", "message.reaction"}
                ] + recovered
        turn = scoring.Turn(events, steps)
        joined = [case["id"] for case in chain]
        for case in chain:
            result = {"arc": arc["id"], **scoring.verdict(case, turn)}
            if timed_out:
                result["timed_out"] = True
                result["problems"] = [*result["problems"], "turn timed out before settling"]
                result["passed"] = False
            if len(chain) > 1:
                result["one_turn_with"] = [other for other in joined if other != case["id"]]
            results.append(result)
    return results


def run_suite(
    model: str,
    document: Json,
    *,
    arcs: set[str] | None = None,
    limit: int | None = None,
    openai: AsyncOpenAI | None = None,
) -> list[Json]:
    scoring = _scoring()
    chosen = [arc for arc in document["arcs"] if arcs is None or arc["id"] in arcs]
    results: list[Json] = []
    with profile(model, openai=openai) as client:
        for arc in chosen:
            remaining = None if limit is None else limit - len(results)
            if remaining is not None and remaining <= 0:
                break
            results.extend(run_arc(client, arc, document["setup"], scoring, limit=remaining))
    return results


def main() -> None:
    from atlas import config

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=config.language_model().model)
    parser.add_argument("--arc", action="append", dest="arcs", help="ARC01 … ARC16; repeatable")
    parser.add_argument("--limit", type=int, default=None, help="run only the first N cases")
    parser.add_argument("--label", default="", help="added to the report's name, such as main")
    known = parser.parse_known_args()[0]
    if known.limit is not None and known.limit <= 0:
        raise SystemExit("--limit must be positive")
    results = run_suite(
        known.model,
        load_cases(),
        arcs=set(known.arcs) if known.arcs else None,
        limit=known.limit,
    )
    write_report(HERE, f"{known.model}+{known.label}" if known.label else known.model, results)


if __name__ == "__main__":
    main()
