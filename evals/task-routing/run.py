"""Evaluate routing and general delegation through Atlas's authenticated public chat API."""

from __future__ import annotations

import argparse
import contextlib
import importlib.util
import json
import os
import tempfile
import time
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from openai import AsyncOpenAI
from starlette.websockets import WebSocketDisconnect

from atlas import config, paths
from atlas.api.app import create_app
from atlas.integrations.providers import Providers
from atlas.memory import your_voice
from atlas.memory.store import MemoryStore
from atlas.store.db import connect
from atlas.store.rolodex_pages import Change, write
from evals import rolodex
from evals.engine import REP_ADDRESS, Press, recorded_steps
from evals.mailbox import MAIL
from evals.runner import (
    WEAKER_MODEL,
    models,
    task_models_file,
    trial_switches,
    vault_key,
    write_report,
)
from tests.api.cloud_computers import name_cloud_computer
from tests.api.google_accounts import connect_google
from tests.api.rep_client import browser_beside, rep_client
from tests.api.rpc import Rpc
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_tavily import FakeTavily

type Json = dict[str, Any]

HERE = Path(__file__).parent

_WORKING_STATUSES = frozenset({"ready", "running"})
_ACTIVE_WAITS = frozenset(
    {"children", "command", "background-command", "coding-job", "capacity", "provider"}
)
_NORMAL_WAITS = frozenset({"approval", "answer"})
_DEFAULT_LIMIT_SECONDS = 180.0
_POLL_SECONDS = 0.05
_RESULT_GRACE_SECONDS = 1.0
_MAX_RECONNECTS = 10


class _RpcSession:
    """One `/ws` client that reconnects and replays missed session events after a disconnect."""

    def __init__(self, desktop: TestClient) -> None:
        self._desktop = desktop
        self._stack = contextlib.ExitStack()
        self.rpc = self._open()

    def _open(self) -> Rpc:
        return Rpc(self._stack.enter_context(self._desktop.websocket_connect("/ws")))

    def __enter__(self) -> _RpcSession:
        return self

    def __exit__(self, *_: object) -> None:
        self._stack.close()

    def reconnect(self, session: str, epoch: str, last_seen: int) -> tuple[list[Json], int]:
        self._stack.close()
        self._stack = contextlib.ExitStack()
        self.rpc = self._open()
        caught_up = self.rpc.call(
            "session.events.since",
            {"session_id": session, "epoch": epoch, "last_seen": last_seen},
        )
        events = list(caught_up.get("events") or [])
        latest_seq = int(caught_up.get("latest_seq") or last_seen)
        return events, latest_seq


def observe_case(
    model: str,
    case: dict[str, Any],
    *,
    openai: AsyncOpenAI | None = None,
    limit_seconds: float = _DEFAULT_LIMIT_SECONDS,
) -> tuple[Press, Json]:
    previous_home = os.environ.get("ATLAS_HOME")
    previous_vault = os.environ.get("ATLAS_VAULT_KEY")
    try:
        with tempfile.TemporaryDirectory() as home, task_models_file(Path(home), model):
            os.environ["ATLAS_HOME"] = home
            os.environ["ATLAS_VAULT_KEY"] = vault_key()
            _seed_profile(case)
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
                _RpcSession(client) as ws,
                browser_beside(client) as browser,
            ):
                connect_google(ws.rpc, browser, google, REP_ADDRESS)
                created = ws.rpc.call("session.create")
                session, epoch = str(created["session_id"]), str(created.get("epoch") or "")
                events, last_seen, heard = _submit_first_turn(
                    ws, session, case["instruction"], epoch=epoch, limit_seconds=limit_seconds
                )
                steps = recorded_steps(session)
                later, state = _follow_until_settled(
                    ws,
                    session,
                    epoch=epoch,
                    last_seen=last_seen,
                    heard=heard,
                    limit_seconds=limit_seconds,
                )
                return Press(steps + _through_last_complete(events + later)), state
    finally:
        _restore_env("ATLAS_HOME", previous_home)
        _restore_env("ATLAS_VAULT_KEY", previous_vault)


def run_case(
    model: str,
    case: dict[str, Any],
    *,
    openai: AsyncOpenAI | None = None,
    limit_seconds: float = _DEFAULT_LIMIT_SECONDS,
) -> Press:
    press, _ = observe_case(model, case, openai=openai, limit_seconds=limit_seconds)
    return press


def _seed_profile(case: dict[str, Any]) -> None:
    paths.config_file().write_text(
        "execution:\n  task_usd: 1\n  profile_day_usd: 2\n  iterations: 12\n" + trial_switches()
    )
    name_cloud_computer()
    your_voice.save("Write concise factual replies.", at=datetime.now(UTC).timestamp())
    if memory := case.get("memory"):
        MemoryStore().add("memory", memory)
    if wiki := case.get("wiki"):
        _migrate_like_engine_start()
        slug = "-".join(wiki["name"].lower().split())
        page = (
            f"---\nkind: person\nname: {wiki['name']}\nupdated: 2026-10-23\n---\n\n"
            f"# {wiki['name']}\n\n{wiki['fact']}\n\nUncertainties: none.\n"
        )
        write([Change(f"people/{slug}.md", page)], by="atlas", why="eval case")
    if case.get("rolodex"):
        _migrate_like_engine_start()
        rolodex.fill()


def _restore_env(key: str, previous: str | None) -> None:
    if previous is None:
        os.environ.pop(key, None)
    else:
        os.environ[key] = previous


def _migrate_like_engine_start() -> None:
    connect().close()


def _collect_session_events(
    raw: list[Json],
    session: str,
    last_seen: int,
    heard: tuple[str, str],
) -> tuple[list[Json], int, tuple[str, str], bool]:
    kept: list[Json] = []
    heard_text, heard_error = heard
    saw_complete = False
    for event in raw:
        if event.get("session_id") != session:
            continue
        seq = event.get("seq")
        if isinstance(seq, int):
            if seq <= last_seen:
                continue
            last_seen = seq
        kept.append(event)
        if event.get("type") == "message.complete":
            payload: Json = dict(event.get("payload") or {})
            heard_text = str(payload.get("text") or "")
            heard_error = str(payload.get("error") or "")
            saw_complete = True
    return kept, last_seen, (heard_text, heard_error), saw_complete


def _submit_first_turn(
    ws: Any,
    session: str,
    text: str,
    *,
    epoch: str,
    limit_seconds: float,
) -> tuple[list[Json], int, tuple[str, str]]:
    accepted = ws.rpc.call("prompt.submit", {"session_id": session, "text": text})
    assert accepted["status"] == "streaming", accepted
    deadline = time.monotonic() + limit_seconds
    events: list[Json] = []
    last_seen = 0
    heard = ("", "")
    disconnects = 0
    while True:
        try:
            batch, last_seen, heard, saw_complete = _collect_session_events(
                ws.rpc.received(), session, last_seen, heard
            )
            events.extend(batch)
            disconnects = 0
            if saw_complete:
                return _through_last_complete(events), last_seen, heard
        except WebSocketDisconnect:
            disconnects += 1
            if disconnects > _MAX_RECONNECTS:
                raise
            replayed, latest = ws.reconnect(session, epoch, last_seen)
            batch, last_seen, heard, saw_complete = _collect_session_events(
                replayed, session, last_seen, heard
            )
            last_seen = max(last_seen, latest)
            events.extend(batch)
            if saw_complete:
                return _through_last_complete(events), last_seen, heard
        if time.monotonic() >= deadline:
            return _ensure_complete_tail(events), last_seen, heard
        time.sleep(_POLL_SECONDS)


def _follow_until_settled(
    ws: Any,
    session: str,
    *,
    epoch: str,
    last_seen: int,
    heard: tuple[str, str],
    limit_seconds: float = _DEFAULT_LIMIT_SECONDS,
) -> tuple[list[Json], Json]:
    deadline = time.monotonic() + limit_seconds
    events: list[Json] = []
    disconnects = 0
    result_wait_until: float | None = None
    status = "completed"
    wait_reason: str | None = None
    while True:
        try:
            batch, last_seen, heard, _ = _collect_session_events(
                ws.rpc.received(), session, last_seen, heard
            )
            events.extend(batch)
            root = _root_task(ws.rpc, session)
            status = str(root["status"])
            raw_wait = root.get("wait_reason")
            wait_reason = str(raw_wait) if raw_wait is not None else None
            result = str(root.get("result") or "")
            disconnects = 0
            if _is_actively_working(status, wait_reason):
                result_wait_until = None
            elif _may_have_inflight_reply(status, wait_reason, result, heard):
                if result_wait_until is None:
                    result_wait_until = min(deadline, time.monotonic() + _RESULT_GRACE_SECONDS)
                if time.monotonic() >= result_wait_until:
                    break
            else:
                break
        except WebSocketDisconnect:
            disconnects += 1
            if disconnects > _MAX_RECONNECTS:
                raise
            if time.monotonic() >= deadline:
                return events, {"status": status, "wait_reason": wait_reason, "timed_out": True}
            replayed, latest = ws.reconnect(session, epoch, last_seen)
            batch, last_seen, heard, _ = _collect_session_events(
                replayed, session, last_seen, heard
            )
            last_seen = max(last_seen, latest)
            events.extend(batch)
            time.sleep(min(_POLL_SECONDS, 0.05))
            continue
        if time.monotonic() >= deadline:
            return events, {"status": status, "wait_reason": wait_reason, "timed_out": True}
        time.sleep(_POLL_SECONDS)
    return events, {"status": status, "wait_reason": wait_reason, "timed_out": False}


def _root_task(rpc: Any, session: str) -> Json:
    roots = [
        t for t in rpc.call("task.list", {"session_id": session})["tasks"] if not t["parent_id"]
    ]
    return max(roots, key=lambda task: float(task.get("created_at") or 0.0))


def _is_actively_working(status: str, wait_reason: str | None) -> bool:
    return status in _WORKING_STATUSES or (status == "waiting" and wait_reason in _ACTIVE_WAITS)


def _may_have_inflight_reply(
    status: str, wait_reason: str | None, result: str, heard: tuple[str, str]
) -> bool:
    if not result or result in heard:
        return False
    return status == "completed" or (status == "waiting" and wait_reason in _NORMAL_WAITS)


def _through_last_complete(events: list[Json]) -> list[Json]:
    for index in range(len(events) - 1, -1, -1):
        if events[index].get("type") == "message.complete":
            return events[: index + 1]
    return _ensure_complete_tail(events)


def _ensure_complete_tail(events: list[Json]) -> list[Json]:
    if events and events[-1].get("type") == "message.complete":
        return events
    return [*events, {"type": "message.complete", "payload": {"status": "error", "text": ""}}]


def _load_scoring() -> Any:
    specification = importlib.util.spec_from_file_location("routing_scoring", HERE / "scoring.py")
    assert specification and specification.loader
    scoring = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(scoring)
    return scoring


def score_case(
    case: dict[str, Any], press: Press, state: Json, *, scoring: Any | None = None
) -> Json:
    scorer = scoring or _load_scoring()
    verdict: Json = dict(scorer.verdict(case, press))
    problems: list[str] = list(verdict.get("problems", []))
    status = state.get("status")
    wait_reason = state.get("wait_reason")
    if state.get("timed_out"):
        problems.append("task timed out")
    elif status == "failed":
        problems.append("task failed")
    elif status == "stopped":
        problems.append("task stopped")
    elif status == "waiting" and wait_reason not in _NORMAL_WAITS:
        problems.append(f"task halted waiting on {wait_reason or 'unknown'}")
    verdict["problems"] = problems
    verdict["passed"] = not problems
    verdict["status"] = status
    verdict["wait_reason"] = wait_reason
    verdict["timed_out"] = bool(state.get("timed_out"))
    return verdict


def main(argv: list[str] | None = None) -> None:
    scoring = _load_scoring()
    cases: list[dict[str, Any]] = json.loads((HERE / "cases.json").read_text())
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", action="append", dest="cases")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--timeout", type=float, default=_DEFAULT_LIMIT_SECONDS)
    parser.add_argument("--model", action="append", dest="models")
    args = parser.parse_known_args(argv)[0]
    if args.cases:
        cases = [case for case in cases if case["name"] in args.cases]
    if args.limit is not None:
        cases = cases[: args.limit]
    chosen_models = (
        args.models
        if argv is not None and args.models
        else [config.language_model().model, WEAKER_MODEL]
        if argv is not None
        else models(__doc__)
    )
    for model in chosen_models:
        results: list[dict[str, Any]] = []
        for case in cases:
            press, state = observe_case(model, case, limit_seconds=args.timeout)
            results.append(
                {"name": case["name"], **score_case(case, press, state, scoring=scoring)}
            )
        write_report(HERE, model, results)


if __name__ == "__main__":
    main()
