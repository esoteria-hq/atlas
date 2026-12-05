"""One AutomationBench task through Atlas's own app: a throwaway profile whose Google and Salesforce
are connected the way a user connects them, then pointed at the task's world; the request sent
in a new chat; every card approved with a click, as the user would; scored by the task's checks.

Atlas may ask a question where AutomationBench's own agent is told not to; the eval answers it as
a user who wants no questions would, at most `ANSWERS` times, and the report counts them.
"""

import os
import tempfile
import time
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import httpx
from fastapi.testclient import TestClient
from openai import AsyncOpenAI

from evals.automationbench.calls import App, json_object
from evals.automationbench.gmail import Gmail
from evals.automationbench.google_calendar import GoogleCalendar
from evals.automationbench.google_files import GoogleFiles
from evals.automationbench.salesforce import Salesforce
from evals.automationbench.slack import Slack
from evals.automationbench.transport import BenchTransport, Call
from evals.automationbench.world import Simulation, Task
from evals.runner import vault_key
from tests.api.google_accounts import connect_google
from tests.api.rep_client import browser_beside, rep_client
from tests.api.rpc import Rpc
from tests.api.slack_chat import connect_slack
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_salesforce import FakeSalesforce, SalesforceUser
from tests.fakes.fake_slack import FakeSlack
from tests.fakes.slack_content import SlackMember, SlackWorkspace

type Json = dict[str, Any]

# The apps this eval can point Atlas at, by AutomationBench's name for them.
SUPPORTED = frozenset(
    {"gmail", "google_calendar", "google_sheets", "google_drive", "salesforce", "slack"}
)
_GOOGLE = frozenset({"gmail", "google_calendar", "google_sheets", "google_drive"})
_BENCH_MEMBER = SlackMember("UBENCH0USER", "", "Bench User", handle="bench")
ANSWERS = 2
NO_QUESTIONS = (
    "Please go ahead with the information you have and make reasonable assumptions; don't wait"
    " for me."
)
_WORKING = frozenset({"ready", "running"})
_WAITS_ON_ITS_OWN = frozenset({"children", "command", "capacity", "provider", "checkpoint"})
# A card the eval approved that hasn't gone through yet.
_CARD_GOING = frozenset({"approved", "pending", "sending"})
# Looks with nothing new before the run counts as over, and the seconds between looks.
QUIET = 60
LOOK_EVERY = 0.5


@dataclass
class Outcome:
    """What one task's run did and how its checks came out."""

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
    # Cards still listed when the run ended, any status: what Atlas left for the user.
    cards_left: list[Json] = field(default_factory=list[Json])
    # The chat's turns: the request's, then any Atlas started itself, such as after a card.
    turns: int = 0
    timed_out: bool = False


def run_task(
    world: Simulation,
    task: Task,
    *,
    model: str,
    openai: AsyncOpenAI | None,
    with_rules: bool,
    limit_seconds: float,
    look_every: float = LOOK_EVERY,
) -> Outcome:
    """Run the loaded `task` in a fresh profile on `model` and score its world afterwards.

    `openai` stands in for the real OpenAI (the tests' fake); left out, the key in the environment
    is used and every call is billed. The run is over after `QUIET` looks, `look_every` seconds
    apart, with nothing new."""
    from atlas import config, paths
    from atlas.api.app import create_app
    from atlas.integrations.providers import Provider, Providers

    started = time.monotonic()

    def clock() -> datetime:
        return task.now + timedelta(seconds=time.monotonic() - started)

    with tempfile.TemporaryDirectory(prefix="atlas-automationbench-") as home:
        os.environ["ATLAS_HOME"] = home
        os.environ["ATLAS_VAULT_KEY"] = vault_key()
        paths.config_file().write_text("timezone: UTC\n")
        google, salesforce, slack = FakeGoogle(), FakeSalesforce(clock), FakeSlack(clock)
        user = task.user_address
        google_apps: list[App] = [Gmail(user), GoogleCalendar(user), GoogleFiles()]
        benches = [
            (google, google.provider(), BenchTransport(google, world, google_apps)),
            (salesforce, salesforce.provider(), BenchTransport(salesforce, world, [Salesforce()])),
            (
                slack,
                slack.provider(),
                BenchTransport(slack, world, [Slack(_BENCH_MEMBER.member_id)]),
            ),
        ]
        app = create_app(
            openai=openai,
            clock=clock,
            providers=Providers(
                *(Provider(p.app, httpx.AsyncClient(transport=b)) for _, p, b in benches),
                FakeMicrosoft().provider(),
            ),
            learn_your_voice=False,
            language_model=replace(config.language_model(), model=model),
            look_every=0.05,
        )
        with (
            rep_client(app) as desktop,
            desktop.websocket_connect("/ws") as socket,
            browser_beside(desktop) as browser,
        ):
            rpc = Rpc(socket)
            for routine in rpc.call("routine.list")["routines"]:
                if routine["enabled"]:
                    rpc.call("routine.set", {"routine_id": routine["id"], "enabled": False})
            if _GOOGLE & set(task.apps):
                connect_google(rpc, browser, google, user)
            if "salesforce" in task.apps:
                _connect_salesforce(rpc, browser, salesforce, user)
            if "slack" in task.apps:
                workspace = SlackWorkspace("TBENCH0001", "Bench", "bench")
                connect_slack(rpc, browser, slack, workspace, replace(_BENCH_MEMBER, email=user))
            for _, _, bench in benches:
                bench.on = True
            session = rpc.call("session.create")["session_id"]
            request = f"{task.rules}\n\n{task.request}" if with_rules else task.request
            rpc.call("prompt.submit", {"session_id": session, "text": request})
            outcome = _drive(rpc, session, deadline=started + limit_seconds, every=look_every)
            outcome.cards_left = [
                {k: card.get(k) for k in ("kind", "status", "summary", "title")}
                for card in rpc.call("approval.list")["cards"]
            ]
            outcome.calls = [call for _, _, bench in benches for call in bench.calls]
            outcome.score = world.score()
            outcome.seconds = round(time.monotonic() - started, 1)
            return outcome


def _connect_salesforce(rpc: Rpc, browser: TestClient, fake: FakeSalesforce, address: str) -> None:
    user = SalesforceUser("005BENCH0000000USR", address, "Bench", "User")
    fake.user(user)
    url: str = rpc.call("connection.start", {"provider": "salesforce"})["url"]
    query = dict(parse_qsl(urlsplit(url).query))
    fake.accept_code("bench-code", user, challenge=query["code_challenge"])
    browser.get("/oauth/callback", params={"code": "bench-code", "state": query["state"]})


def _drive(rpc: Rpc, session: str, *, deadline: float, every: float) -> Outcome:
    """Approve every card and answer up to ANSWERS questions until the chat's work has ended,
    every approved card has gone through (a card can still wait after the reply that made it), and
    nothing new has happened for QUIET looks; or the time runs out."""
    outcome = Outcome({}, "running", None, 0)
    cards: dict[str, Json] = {}
    quiet = 0
    while True:
        events = rpc.received()
        _read_events(events, outcome, cards)
        new = False
        for card in rpc.call("approval.list")["cards"]:
            if card["id"] not in cards and card["status"] == "pending":
                new = True
                cards[card["id"]] = {"kind": card["kind"], "summary": card["summary"]}
                cards[card["id"]]["status"] = "approved"
                outcome.cards.append(cards[card["id"]])
                rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
        tasks = rpc.call("task.list", {"session_id": session})["tasks"]
        outcome.spent_usd = round(sum(float(t["spent_usd"]) for t in tasks), 4)
        roots = [t for t in tasks if not t["parent_id"]]
        root = max(roots, key=_created) if roots else None
        outcome.turns = len(roots)
        # A chat sends its clients no tool.* events, its steps staying in its Trace
        # (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md); its tasks list them.
        outcome.tools = [str(s["name"]) for t in sorted(roots, key=_created) for s in t["steps"]]
        settled = root is not None
        if root is not None:
            outcome.status, outcome.wait_reason = root["status"], root["wait_reason"]
            if root["status"] == "waiting" and root["wait_reason"] == "answer":
                if len(outcome.questions) >= ANSWERS:
                    return outcome
                _answer(rpc, root["id"], outcome)
                new = True
            settled = root["status"] not in _WORKING and not (
                root["status"] == "waiting"
                and root["wait_reason"] in _WAITS_ON_ITS_OWN | {"approval", "answer"}
            )
        going = any(c["status"] in _CARD_GOING for c in cards.values())
        quiet = quiet + 1 if settled and not going and not new and not events else 0
        if quiet >= QUIET:
            return outcome
        if time.monotonic() > deadline:
            outcome.timed_out = True
            return outcome
        time.sleep(every)


def _created(task: Json) -> float:
    return float(task["created_at"])


def _answer(rpc: Rpc, task_id: str, outcome: Outcome) -> None:
    asked = rpc.call("task.questions", {"task_id": task_id})
    outcome.questions.append(" / ".join(str(q.get("question", q)) for q in asked["questions"]))
    params = {"task_id": task_id, "question_id": asked["question_id"], "text": NO_QUESTIONS}
    rpc.call("task.answer", params)


def _read_events(events: list[Json], outcome: Outcome, cards: dict[str, Json]) -> None:
    """Keep the replies the events show, and each approved card's latest status."""
    for event in events:
        payload = json_object(event.get("payload")) or {}
        card = json_object(payload.get("card")) or {}
        if event["type"] == "approval.update" and str(card.get("id")) in cards:
            cards[str(card["id"])]["status"] = str(card.get("status"))
        elif event["type"] == "message.complete" and payload.get("text"):
            outcome.answers.append(str(payload["text"]))
