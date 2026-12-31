"""One AutomationBench task through Atlas's own app: a throwaway profile whose Google and Salesforce
are connected the way a user connects them, then pointed at the task's world; the request sent
in a new chat; every card approved with a click, as the user would; scored by the task's checks.
"""

import contextlib
import json
import os
import sqlite3
import tempfile
import time
from collections.abc import Generator
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import httpx
from fastapi.testclient import TestClient
from openai import AsyncOpenAI
from starlette.websockets import WebSocketDisconnect

from evals.automationbench.calls import json_object
from evals.automationbench.gmail import Gmail
from evals.automationbench.google_calendar import GoogleCalendar
from evals.automationbench.google_files import GoogleFiles
from evals.automationbench.hubspot import HubSpot, connect_hubspot
from evals.automationbench.salesforce import Salesforce
from evals.automationbench.slack import Slack
from evals.automationbench.transport import BenchTransport, Call
from evals.automationbench.world import Simulation, Task
from evals.engine import routines_off
from evals.runner import task_models_file, vault_key
from tests.api.google_accounts import connect_google
from tests.api.rep_client import browser_beside, rep_client
from tests.api.rpc import Rpc
from tests.api.slack_chat import connect_slack
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_hubspot import FakeHubSpot
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_salesforce import FakeSalesforce, SalesforceUser
from tests.fakes.fake_slack import FakeSlack
from tests.fakes.slack_content import SlackMember, SlackWorkspace

type Json = dict[str, Any]

SUPPORTED = frozenset(
    {"gmail", "google_calendar", "google_sheets", "google_drive", "hubspot", "salesforce", "slack"}
)
_GOOGLE = frozenset({"gmail", "google_calendar", "google_sheets", "google_drive"})
_DRIVE_READONLY = "https://www.googleapis.com/auth/drive.readonly"
_BENCH_MEMBER = SlackMember("UBENCH0USER", "", "Bench User", handle="bench")
ANSWERS = 2
NO_QUESTIONS = (
    "Please go ahead with the information you have and make reasonable assumptions; don't wait"
    " for me."
)
_WORKING = frozenset({"ready", "running"})
_WAITS_ON_ITS_OWN = frozenset({"children", "command", "capacity", "provider", "checkpoint"})
_INFRA_WAITS = frozenset({"model", "provider-exhausted", "plan-limit"})
_CARD_GOING = frozenset({"approved", "pending", "sending"})
QUIET_LOOKS_IN_A_ROW = 8
LOOK_EVERY = 0.5
_MAX_RECONNECT_ATTEMPTS = 10
_TRACE_TABLES = ("runs", "trace_calls", "trace_tool_calls", "trace_texts")


def infra_wait_error(status: str, wait_reason: str | None) -> str | None:
    """Return an infra-error label when a task stopped on a provider or budget hold."""
    if status == "waiting" and wait_reason in _INFRA_WAITS:
        return f"task halted waiting on {wait_reason}"
    return None


@dataclass
class Outcome:
    score: Json
    status: str
    wait_reason: str | None
    seconds: float
    answers: list[str] = field(default_factory=list[str])
    tools: list[str] = field(default_factory=list[str])
    cards: list[Json] = field(default_factory=list[Json])
    questions: list[str] = field(default_factory=list[str])
    calls: list[Call] = field(default_factory=list[Call])
    spent_usd: float = 0
    cards_left: list[Json] = field(default_factory=list[Json])
    turns: int = 0
    timed_out: bool = False
    infra_error: str | None = None


def timezone_for(now: datetime) -> str:
    """IANA timezone name from `now` when it carries one, else UTC."""
    key = getattr(now.tzinfo, "key", None)
    return key if isinstance(key, str) and key else "UTC"


def export_trace(trace_out: Path, task: Task, outcome: Outcome, db_path: Path) -> None:
    """Write the task, outcome, score, world calls, and read-only Atlas trace tables to JSON."""
    payload: Json = {
        "task": {
            "domain": task.domain,
            "example_id": task.example_id,
            "name": task.name,
            "apps": list(task.apps),
            "request": task.request,
            "now": task.now.isoformat(),
        },
        "outcome": {
            "status": outcome.status,
            "wait_reason": outcome.wait_reason,
            "timed_out": outcome.timed_out,
            "infra_error": outcome.infra_error,
            "seconds": outcome.seconds,
            "spent_usd": outcome.spent_usd,
            "turns": outcome.turns,
            "tools": outcome.tools,
            "cards": outcome.cards,
            "cards_left": outcome.cards_left,
            "questions": outcome.questions,
            "answers": outcome.answers,
        },
        "score": outcome.score,
        "world_calls": [asdict(call) for call in outcome.calls],
        "atlas_traces": _read_atlas_traces(db_path),
    }
    trace_out.parent.mkdir(parents=True, exist_ok=True)
    trace_out.write_text(json.dumps(payload, indent=2, default=str) + "\n")


def _read_atlas_traces(db_path: Path) -> Json:
    traces: Json = {table: [] for table in _TRACE_TABLES}
    if not db_path.is_file():
        return traces
    try:
        conn = sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)
    except sqlite3.Error:
        return traces
    try:
        conn.row_factory = sqlite3.Row
        for table in _TRACE_TABLES:
            try:
                rows = conn.execute(f"SELECT * FROM {table}").fetchall()
                traces[table] = [dict(row) for row in rows]
            except sqlite3.OperationalError:
                traces[table] = []
    finally:
        conn.close()
    return traces


@contextlib.contextmanager
def _profile_env(home: str) -> Generator[None]:
    previous = {key: os.environ.get(key) for key in ("ATLAS_HOME", "ATLAS_VAULT_KEY")}
    os.environ["ATLAS_HOME"] = home
    os.environ["ATLAS_VAULT_KEY"] = vault_key()
    try:
        yield
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def run_task(
    world: Simulation,
    task: Task,
    *,
    model: str,
    openai: AsyncOpenAI | None,
    with_rules: bool,
    limit_seconds: float,
    look_every: float = LOOK_EVERY,
    quiet_looks: int = QUIET_LOOKS_IN_A_ROW,
    trace_out: Path | None = None,
) -> Outcome:
    """Run the loaded `task` in a fresh profile on `model` and score its world afterwards.

    `openai` stands in for the real OpenAI; left out, every call is billed."""
    from atlas import config, paths
    from atlas.api.app import create_app
    from atlas.integrations.providers import Provider, Providers

    started = time.monotonic()

    def clock() -> datetime:
        return task.now + timedelta(seconds=time.monotonic() - started)

    with (
        tempfile.TemporaryDirectory(prefix="atlas-automationbench-") as home,
        _profile_env(home),
        task_models_file(Path(home), model),
    ):
        tz = timezone_for(task.now)
        paths.config_file().write_text(f"timezone: {tz}\ncard_valuation: false\n")
        google, hubspot, salesforce, slack = (
            FakeGoogle(),
            FakeHubSpot(clock),
            FakeSalesforce(clock),
            FakeSlack(clock),
        )
        user = task.user_address
        benches = [
            (
                google.provider(),
                BenchTransport(google, world, [Gmail(user), GoogleCalendar(user), GoogleFiles()]),
            ),
            (hubspot.provider(), BenchTransport(hubspot, world, [HubSpot(user, time_zone=tz)])),
            (salesforce.provider(), BenchTransport(salesforce, world, [Salesforce()])),
            (slack.provider(), BenchTransport(slack, world, [Slack(_BENCH_MEMBER.member_id)])),
        ]
        app = create_app(
            openai=openai,
            clock=clock,
            providers=Providers(
                *(Provider(p.app, httpx.AsyncClient(transport=b)) for p, b in benches),
                FakeMicrosoft().provider(),
            ),
            learn_your_voice=False,
            language_model=replace(config.language_model(), model=model),
            look_every=0.05,
        )
        with (
            rep_client(app) as desktop,
            _RpcSession(desktop) as client,
            browser_beside(desktop) as browser,
        ):
            routines_off(client.rpc)
            _connect_apps(client.rpc, browser, task.apps, user, google, hubspot, salesforce, slack)
            for _, bench in benches:
                bench.on = True
            created = client.rpc.call("session.create")
            session, epoch = str(created["session_id"]), str(created["epoch"])
            request = f"{task.rules}\n\n{task.request}" if with_rules else task.request
            client.rpc.call("prompt.submit", {"session_id": session, "text": request})
            outcome = _drive(
                client,
                session,
                epoch=epoch,
                deadline=started + limit_seconds,
                every=look_every,
                quiet_looks=quiet_looks,
            )
            outcome.cards_left = [
                {k: card.get(k) for k in ("kind", "status", "summary", "title")}
                for card in _remaining_cards(client, session, epoch)
            ]
            outcome.calls = [call for _, bench in benches for call in bench.calls]
            outcome.score = world.score()
            outcome.seconds = round(time.monotonic() - started, 1)
        if trace_out is not None:
            export_trace(trace_out, task, outcome, paths.database())
        return outcome


def google_scopes_for(apps: list[str]) -> list[str] | None:
    """Eval-only Google scopes: tasks that seed `google_drive` connect with `drive.readonly` (which
    Atlas supports for existing/Stage-2 accounts) while Sheets-only tasks stay on Stage-1
    `drive.file`."""
    if "google_drive" not in apps:
        return None
    from atlas.integrations.google import GOOGLE_SCOPES

    return [*GOOGLE_SCOPES, _DRIVE_READONLY]


def _connect_apps(
    rpc: Rpc,
    browser: TestClient,
    apps: list[str],
    user: str,
    google: FakeGoogle,
    hubspot: FakeHubSpot,
    salesforce: FakeSalesforce,
    slack: FakeSlack,
) -> None:
    if _GOOGLE & set(apps):
        connect_google(rpc, browser, google, user, scopes=google_scopes_for(apps))
    if "hubspot" in apps:
        connect_hubspot(rpc, browser, hubspot, user)
    if "salesforce" in apps:
        _connect_salesforce(rpc, browser, salesforce, user)
    if "slack" in apps:
        workspace = SlackWorkspace("TBENCH0001", "Bench", "bench")
        connect_slack(rpc, browser, slack, workspace, replace(_BENCH_MEMBER, email=user))


def _connect_salesforce(rpc: Rpc, browser: TestClient, fake: FakeSalesforce, address: str) -> None:
    user = SalesforceUser("005BENCH0000000USR", address, "Bench", "User")
    fake.user(user)
    url: str = rpc.call("connection.start", {"provider": "salesforce"})["url"]
    query = dict(parse_qsl(urlsplit(url).query))
    fake.accept_code("bench-code", user, challenge=query["code_challenge"])
    browser.get("/oauth/callback", params={"code": "bench-code", "state": query["state"]})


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

    def reconnect(self, session: str, epoch: str, last_seen: int) -> tuple[list[Json], bool, int]:
        self._stack.close()
        self._stack = contextlib.ExitStack()
        self.rpc = self._open()
        caught_up = self.rpc.call(
            "session.events.since",
            {"session_id": session, "epoch": epoch, "last_seen": last_seen},
        )
        events = list(caught_up.get("events") or [])
        truncated = bool(caught_up.get("truncated"))
        latest_seq = int(caught_up.get("latest_seq") or last_seen)
        return events, truncated, latest_seq


def _remaining_cards(client: _RpcSession, session: str, epoch: str) -> list[Json]:
    try:
        return list(client.rpc.call("approval.list")["cards"])
    except WebSocketDisconnect:
        client.reconnect(session, epoch, 0)
        return list(client.rpc.call("approval.list")["cards"])


def _reconnect_and_sync(
    client: _RpcSession,
    session: str,
    epoch: str,
    last_seen: int,
    outcome: Outcome,
    cards: dict[str, Json],
    pending_approvals: dict[str, Json],
) -> int:
    replayed, truncated, latest_seq = client.reconnect(session, epoch, last_seen)
    last_seen = _read_events(replayed, outcome, cards, session=session, last_seen=last_seen)
    if truncated:
        last_seen = max(last_seen, latest_seq)
        history = client.rpc.call("session.history", {"session_id": session})["messages"]
        stored_answers = [
            str(msg["text"]) for msg in history if msg.get("role") == "atlas" and msg.get("text")
        ]
        # Drain live events delivered before history completed so they are not re-appended.
        last_seen = _read_events(
            client.rpc.received(), outcome, cards, session=session, last_seen=last_seen
        )
        if stored_answers and (not outcome.answers or len(stored_answers) >= len(outcome.answers)):
            outcome.answers = stored_answers
    listed = client.rpc.call("approval.list", {"include_recent": True})["cards"]
    by_id = {str(card["id"]): card for card in listed}
    for cid, entry in list(pending_approvals.items()):
        current = by_id.get(cid)
        if current is not None and current["status"] != "pending":
            entry["status"] = str(current["status"])
            cards[cid] = entry
            outcome.cards.append(entry)
        pending_approvals.pop(cid, None)
    for cid, entry in cards.items():
        if (current := by_id.get(cid)) is not None:
            entry["status"] = str(current["status"])
    return last_seen


def _drive(
    client: _RpcSession,
    session: str,
    *,
    epoch: str,
    deadline: float,
    every: float,
    quiet_looks: int = QUIET_LOOKS_IN_A_ROW,
) -> Outcome:
    outcome = Outcome({}, "running", None, 0)
    cards: dict[str, Json] = {}
    pending_approvals: dict[str, Json] = {}
    last_seen = 0
    quiet = 0
    consecutive_disconnects = 0
    needs_reconnect = False
    while True:
        try:
            if needs_reconnect:
                last_seen = _reconnect_and_sync(
                    client,
                    session,
                    epoch,
                    last_seen,
                    outcome,
                    cards,
                    pending_approvals,
                )
                needs_reconnect = False
            events = client.rpc.received()
            last_seen = _read_events(events, outcome, cards, session=session, last_seen=last_seen)
            new = False
            for card in client.rpc.call("approval.list")["cards"]:
                if card["id"] not in cards and card["status"] == "pending":
                    new = True
                    entry: Json = {
                        "kind": card["kind"],
                        "summary": card["summary"],
                        "status": "approved",
                    }
                    pending_approvals[card["id"]] = entry
                    client.rpc.call(
                        "approval.decide", {"approval_id": card["id"], "decision": "approve"}
                    )
                    pending_approvals.pop(card["id"], None)
                    cards[card["id"]] = entry
                    outcome.cards.append(entry)
            tasks = client.rpc.call("task.list", {"session_id": session})["tasks"]
            outcome.spent_usd = round(sum(float(t["spent_usd"]) for t in tasks), 4)
            roots = [t for t in tasks if not t["parent_id"]]
            root = max(roots, key=_created) if roots else None
            outcome.turns = len(roots)
            # No tool events in a chat
            # (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
            outcome.tools = [
                str(s["name"]) for t in sorted(roots, key=_created) for s in t["steps"]
            ]
            settled = root is not None
            if root is not None:
                outcome.status, outcome.wait_reason = root["status"], root["wait_reason"]
                if root["status"] == "waiting" and root["wait_reason"] == "answer":
                    if len(outcome.questions) >= ANSWERS:
                        return outcome
                    _answer(client.rpc, root["id"], outcome)
                    new = True
                settled = root["status"] not in _WORKING and not (
                    root["status"] == "waiting"
                    and root["wait_reason"] in _WAITS_ON_ITS_OWN | {"approval", "answer"}
                )
            consecutive_disconnects = 0
        except WebSocketDisconnect:
            consecutive_disconnects += 1
            if consecutive_disconnects > _MAX_RECONNECT_ATTEMPTS:
                raise
            if time.monotonic() > deadline:
                outcome.timed_out = True
                return outcome
            needs_reconnect = True
            quiet = 0
            time.sleep(min(every, 0.05))
            continue
        going = any(c["status"] in _CARD_GOING for c in cards.values())
        quiet = quiet + 1 if settled and not going and not new and not events else 0
        if quiet >= quiet_looks:
            if outcome.infra_error is None:
                outcome.infra_error = infra_wait_error(outcome.status, outcome.wait_reason)
            return outcome
        if time.monotonic() > deadline:
            outcome.timed_out = True
            return outcome
        time.sleep(every)


def _created(task: Json) -> float:
    return float(task["created_at"])


def _answer(rpc: Rpc, task_id: str, outcome: Outcome) -> None:
    asked = rpc.call("task.questions", {"task_id": task_id})
    question_text = " / ".join(str(q.get("question", q)) for q in asked["questions"])
    params = {"task_id": task_id, "question_id": asked["question_id"], "text": NO_QUESTIONS}
    rpc.call("task.answer", params)
    outcome.questions.append(question_text)


def _read_events(
    events: list[Json],
    outcome: Outcome,
    cards: dict[str, Json],
    *,
    session: str,
    last_seen: int,
) -> int:
    for event in events:
        seq = event.get("seq")
        if event.get("session_id") == session and isinstance(seq, int):
            if seq <= last_seen:
                continue
            last_seen = seq
        payload = json_object(event.get("payload")) or {}
        card = json_object(payload.get("card")) or {}
        if event["type"] == "approval.update" and str(card.get("id")) in cards:
            cards[str(card["id"])]["status"] = str(card.get("status"))
        elif event["type"] == "message.complete" and payload.get("text"):
            outcome.answers.append(str(payload["text"]))
    return last_seen
