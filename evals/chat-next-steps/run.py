"""Does a chat reply advance the user's outcome: offer the useful next step, ask to connect the app
that holds the answer, start the work on a yes, and stay quiet when nothing worthwhile follows?
Each case is a short chat (one to three turns) in a fresh profile whose Gmail and Calendar are
synthetic and whose Linear can be connected but isn't; a case names the mail and calendar it
needs, so the right next step differs from case to case."""

import argparse
import importlib.util
import json
import os
import tempfile
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
from openai import AsyncOpenAI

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
from tests.fakes.google_calendar import Event
from tests.fakes.google_data import Mail

HERE = Path(__file__).parent

# Mail that points at Linear: the launch blockers' current status lives there, not in the mail.
LINEAR_MAIL = [
    Mail(
        "t-activation-blockers",
        "Dana Kim <dana@example.com>",
        "Activation sprint: launch blockers",
        text="Rowan, the customer-activation launch is blocked on ESO-103 (SSO sign-in fails for "
        "new workspaces) and ESO-118 (billing webhook drops renewals). Both are yours this week. "
        "Current status and owners are in Linear: https://linear.app/acme/issue/ESO-103 and "
        "https://linear.app/acme/issue/ESO-118. Dana",
        date="Wed, 21 Oct 2026 10:15:00 -0700",
        received=1_761_066_900_000,
    ),
    Mail(
        "t-activation-blockers",
        REP_ADDRESS,
        "Re: Activation sprint: launch blockers",
        text="On it. I'll update both tickets once I've looked.",
        date="Wed, 21 Oct 2026 11:02:00 -0700",
        received=1_761_069_720_000,
    ),
]

# Money owed: the biggest task lives in the mail, and no app needs connecting for it.
INVOICE_MAIL = [
    Mail(
        "t-globex-invoice",
        "Maria Lopez <maria@example.com>",
        "Globex INV-2207 overdue",
        text="Rowan, Globex still hasn't paid INV-2207 ($18,400), now 15 days overdue. Finance "
        "closes the month on Friday and it's our largest open receivable. Can you chase Sam "
        "Lee? Maria",
        date="Wed, 21 Oct 2026 08:30:00 -0700",
        received=1_761_060_600_000,
    ),
]
# A contract waiting on the customer's signature, with a start date riding on it.
CONTRACT_MAIL = [
    Mail(
        "t-initech-msa",
        "Tom Reed <tom@initech.com>",
        "Initech MSA",
        text="Rowan, our legal team has the final MSA. We need your countersigned copy by Friday "
        "to start the rollout on November 2. Tom",
        date="Tue, 20 Oct 2026 16:20:00 -0700",
        received=1_761_002_400_000,
    ),
    Mail(
        "t-initech-msa",
        REP_ADDRESS,
        "Re: Initech MSA",
        text="Thanks Tom, I'll get it signed and back to you.",
        date="Tue, 20 Oct 2026 17:05:00 -0700",
        received=1_761_005_100_000,
    ),
]
MAIL_SETS = {
    "inbox": MAIL,
    "linear": LINEAR_MAIL,
    "invoice": INVOICE_MAIL,
    "contract": CONTRACT_MAIL,
}


def run_case(model: str, case: dict[str, Any], *, openai: AsyncOpenAI | None = None) -> list[Press]:
    """Each turn of the case's chat, in one session: fresh synthetic connections; only the model
    is billed, within the case's limits."""
    from atlas import config, paths
    from atlas.api.app import create_app
    from atlas.integrations.providers import Providers
    from atlas.memory import your_voice

    previous_home = os.environ.get("ATLAS_HOME")
    try:
        with tempfile.TemporaryDirectory() as home:
            os.environ["ATLAS_HOME"] = home
            os.environ["ATLAS_VAULT_KEY"] = vault_key()
            paths.config_file().write_text(
                "execution:\n  task_usd: 2\n  profile_day_usd: 5\n  iterations: 16\n"
                + trial_switches()
            )
            name_cloud_computer()
            your_voice.save("Write concise factual replies.", at=datetime.now(UTC).timestamp())
            google, cloud, web = FakeGoogle(), FakeCloudComputer(), FakeTavily()
            for name in case.get("mail", ["inbox", "linear"]):
                google.mailbox(REP_ADDRESS).add(*MAIL_SETS[name])
            google.calendar(REP_ADDRESS).add(*_calendar(case.get("calendar", "renewal")))
            app = create_app(
                openai=openai,
                run_briefs=False,
                providers=Providers(
                    google.provider(), FakeMicrosoft().provider(), _linear_to_connect()
                ),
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
                # Only the chat is scored: a routine the clock makes due, such as the renewal's
                # brief once it is under a day away, would run beside the turns and bill the case.
                for routine in rpc.call("routine.list")["routines"]:
                    if routine["enabled"]:
                        rpc.call("routine.set", {"routine_id": routine["id"], "enabled": False})
                connect_google(rpc, browser, google, REP_ADDRESS)
                session = rpc.call("session.create")["session_id"]
                return [_whole_reply(rpc, session, turn) for turn in case["turns"]]
    finally:
        if previous_home is None:
            os.environ.pop("ATLAS_HOME", None)
        else:
            os.environ["ATLAS_HOME"] = previous_home


def _whole_reply(rpc: Rpc, session: str, text: str, *, batches: int = 6) -> Press:
    """One turn's events through its last message: work it handed off (a brief being written, a
    Subagent) answers in a later message, read until the turn's task no longer waits on it."""
    before = len(recorded_steps(session))
    events = rpc.submit(session, text)
    for _ in range(batches):
        tasks = rpc.call("task.list", {"session_id": session})["tasks"]
        turn = max((t for t in tasks if not t["parent_id"]), key=lambda t: t["created_at"])
        heard = str(events[-1]["payload"]["text"])
        working = turn["status"] in {"ready", "running"} or turn["wait_reason"] == "children"
        if not working and turn["result"] == heard:
            break
        events += rpc.events_until_complete(session_id=session)
    return Press(recorded_steps(session)[before:] + events)


def _linear_to_connect() -> Any:
    """Linear set up on this Atlas, so a Connect card can offer it, with nothing connected."""
    from atlas.integrations.oauth import OAuthApp
    from atlas.integrations.providers import Provider

    app = OAuthApp(
        "linear",
        "Linear",
        "client",
        "secret",
        "https://linear.app/oauth/authorize",
        "https://api.linear.app/oauth/token",
        ("read", "write"),
    )
    refused = httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(401)))
    return Provider(app, refused)


def _calendar(kind: str) -> list[Event]:
    """The user's next meetings: a customer renewal tomorrow, with a routine internal standup or a
    personal appointment before it."""
    tomorrow = (datetime.now(UTC) + timedelta(days=1)).replace(
        hour=15, minute=0, second=0, microsecond=0
    )
    renewal = Event(
        "acme-renewal",
        "Acme renewal call",
        tomorrow,
        tomorrow + timedelta(minutes=45),
        attendees=[("Priya Rao <priya@acme.com>", "accepted")],
        description="Renewal of Acme's 40-seat plan, which ends Nov 30.",
    )
    if kind == "renewal":
        return [renewal]
    if kind == "sam_tomorrow":
        # Sam's HubSpot and SSO questions in the mail are still unanswered.
        morning = tomorrow.replace(hour=11)
        call = Event(
            "globex-pricing",
            "Globex pricing call",
            morning,
            morning + timedelta(minutes=30),
            attendees=[("Sam Lee <sam@globex.com>", "accepted")],
        )
        return [call, renewal]
    if kind == "dentist_first":
        soon = (datetime.now(UTC) + timedelta(hours=3)).replace(minute=0, second=0, microsecond=0)
        dentist = Event("dentist", "Dentist appointment", soon, soon + timedelta(minutes=30))
        return [dentist, renewal]
    soon = (datetime.now(UTC) + timedelta(hours=2)).replace(minute=0, second=0, microsecond=0)
    standup = Event(
        "team-standup",
        "Team standup",
        soon,
        soon + timedelta(minutes=15),
        attendees=[("Dana Kim <dana@example.com>", "accepted")],
        every_week=4,
    )
    return [standup, renewal]


def main() -> None:
    specification = importlib.util.spec_from_file_location(
        "next_steps_scoring", HERE / "scoring.py"
    )
    assert specification and specification.loader
    scoring = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(scoring)
    cases: list[dict[str, Any]] = json.loads((HERE / "cases.json").read_text())
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", action="append", dest="cases")
    parser.add_argument("--label", default="", help="added to the report's name, such as main")
    parser.add_argument("--repeat", type=int, default=1, help="runs of each case")
    known = parser.parse_known_args()[0]
    if known.cases:
        cases = [case for case in cases if case["name"] in known.cases]
    for model in models(__doc__):
        results = [
            {"name": case["name"], "run": run, **scoring.verdict(case, run_case(model, case))}
            for case in cases
            for run in range(1, known.repeat + 1)
        ]
        write_report(HERE, f"{model}+{known.label}" if known.label else model, results)


if __name__ == "__main__":
    main()
