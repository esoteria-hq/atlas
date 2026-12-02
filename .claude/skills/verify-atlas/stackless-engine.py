"""Isolated real API for Stackless on scripted model, Blitz and Instantly transports; nothing real.

`up --fixture stackless` runs this instead of `atlas serve`: the real engine (`create_app`) in the
run's own profile, switched on for Atlas's own service the way ticket 11 says a server is (a Blitz
key in the environment, the price list and the Profile's Blitz share in config.yaml, and the
Profile's Atlas-supplied Instantly workspace), every key fake and every supplier a fake transport
from `tests/fakes`. The model is scripted: the rep's first chat ask gets a Quote card for a
campaign from Atlas mailboxes, and once the rep presses Pay and start the task finds companies,
people and work emails, plans, writes and launches the campaign. Evidence from this engine is
scripted: real engine and UI, no live-model judgment.
"""

import argparse
import asyncio
import json
import os
import sys
import time
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from typing import Any

import httpx
import uvicorn
from fastapi import FastAPI, Request
from starlette.responses import JSONResponse

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from fixture_model import scripted_model  # beside this file, on the script's path

from atlas import paths
from atlas.api.app import create_app
from atlas.harness.agent import utc_now
from atlas.instantly_workspace import save_workspace
from atlas.integrations.blitz import KEY_NAME
from atlas.integrations.providers import Providers
from atlas.store.db import connect
from atlas.store.frozen_prompts import frozen_tool_catalog
from tests.fakes.fake_blitz import KEY as BLITZ_KEY
from tests.fakes.fake_blitz import FakeBlitz, company, person
from tests.fakes.fake_instantly import FakeInstantly
from tests.fakes.fake_openai import ToolCall, conversation, task_note
from tests.fakes.side_calls import (
    is_side_call,
    is_title_call,
)

type Json = dict[str, Any]

LABEL = "scripted: real engine and UI, no live-model judgment"
# Atlas's own paid service's tools, which the chat's catalog offers with nothing connected.
ATLAS_SERVICE = frozenset(
    {
        "ProposeSalesQuote",
        "FindProspectCompanies",
        "FindProspects",
        "FindProspectEmails",
        "FindProspectPhones",
        "SaveBusinessAddress",
        "ProposeMailboxRenewal",
    }
)
WORKSPACE_KEY = "verification-atlas-workspace-key"

# The server's price list (dated before any run's day) and the Profile's share of the Blitz key.
CONFIG = """price_list:
  blitz_result:
    - dated: 2026-10-01
      supplier_cost_usd: 0.001
      rep_price_usd: 0.001
  instantly_mailbox_month:
    - dated: 2026-10-01
      supplier_cost_usd: 10
      rep_price_usd: 10
  instantly_domain_year:
    - dated: 2026-10-01
      supplier_cost_usd: 15
      rep_price_usd: 15
blitz_share:
  requests_a_second: 10
  records_a_month: 10000
"""

# Pre-warmed domains for sale, two mailboxes each: four mailboxes buy the first two.
FOR_SALE = {
    "reachacme.com": ["sam", "alex"],
    "tryreach.com": ["jo", "kim"],
    "getreach.co": ["ann", "bo"],
}
COMPANIES = [company("Ledgerline"), company("Paywise"), company("Cobalt Pay")]
# Who Blitz's people search finds at them, in order, and the work email it knows for each; the
# last has none, so the rep sees a miss charged nothing.
PEOPLE = [
    (person("Priya Shah", "Head of Sales", COMPANIES[0]), "priya@ledgerline.com"),
    (person("Marcus Webb", "Head of Sales", COMPANIES[1]), "marcus@paywise.com"),
    (person("Elena Ruiz", "VP Sales", COMPANIES[2]), "elena@cobaltpay.com"),
    (person("Sam Cole", "Head of Sales", COMPANIES[2]), None),
]
WHO = "Heads of sales at US Series A fintechs"
QUOTE: Json = {
    "who": WHO,
    "lines": [
        {"step": "companies", "most": 10},
        {"step": "people", "most": 50},
        {"step": "work_emails", "most": 50},
        {"step": "research_and_writing", "most": 50},
    ],
    "mailboxes": {"count": 4, "months": 1},
    "sending": {"emails": 2, "over_days": 4},
}
SEQUENCE: list[Json] = [
    {"id": "intro", "subject": "Payments ops at {company}", "body": "Introduce us"},
    {"id": "follow", "subject": "", "body": "Follow up", "delay_days": 4},
]
WINDOW: Json = {
    "days": ["mon", "tue", "wed", "thu", "fri"],
    "start": "09:00",
    "end": "17:00",
    "timezone": "America/New_York",
    "daily_limit": 40,
}
QUOTED = (
    "I can run this whole campaign myself, with nothing of yours connected. The Quote card shows"
    " each step, the most it can cost and what it leaves of your Atlas balance. Choose how long to"
    " keep the Atlas mailboxes, then press Pay and start."
)
LAUNCHED = (
    "Launched. Priya Shah, Marcus Webb and Elena Ruiz each get 2 emails over 4 days from your 4"
    " Atlas mailboxes. Sam Cole's work email wasn't found, so he wasn't charged for or emailed."
)


def said(content: str, call_id: str | None = None) -> ToolCall:
    """Atlas's message ending the chat's turn: a chat shows only what SendToUser sends."""
    return ToolCall("SendToUser", {"content": content, "end_turn": True}, call_id)


def run_request(body: Json) -> bool:
    """A model call of a chat run, not one the engine makes beside it."""
    return bool(body.get("tools")) and not is_side_call(body)


def a_new_ask(body: Json) -> bool:
    """A run's first call after the rep's own message."""
    items = conversation(body) if run_request(body) else []
    return bool(items) and items[-1].get("role") == "user"


def paid(body: Json) -> bool:
    """The first call of the run Pay and start carries on: the quote's turn ended on its
    SendToUser ("quoted"), whose output is still the conversation's last item, and the Task note
    says the user pressed Pay and start."""
    return after("quoted")(body) and "The user pressed Pay and start" in task_note(body)


def after(call_id: str, then: Callable[[Json], None] = lambda _: None) -> Callable[[Json], bool]:
    """The run's call right after the call `call_id`, once `then` has read what it gave back (as
    the model reads a list's or campaign's id from it)."""

    def answered(body: Json) -> bool:
        items = conversation(body) if run_request(body) else []
        last = items[-1] if items else {}
        if last.get("call_id") != call_id or last.get("type") != "function_call_output":
            return False
        then(json.loads(last["output"]))
        return True

    return answered


class Fixture:
    def __init__(self) -> None:
        self.model = scripted_model()
        # FakeBlitz only reads its clock to stamp requests: the engine's real one serves.
        self.blitz = FakeBlitz(utc_now)  # type: ignore[arg-type]
        self.instantly = FakeInstantly()
        self.made: Json = {}
        self.model.fallback_reply('{"title": "Fintech heads of sales"}', when=is_title_call)
        self.blitz.companies(*COMPANIES)
        for found, email in PEOPLE:
            at = next(c for c in COMPANIES if c["name"] == found["experiences"][0]["company_name"])
            self.blitz.employees(at, found)
            if email:
                self.blitz.email(found["linkedin_url"], email)
        for domain, prefixes in FOR_SALE.items():
            self.instantly.orders.pre_warmed(domain, prefixes)
        self.script()

    def script(self) -> None:
        """The scripted model: the Quote card on the rep's ask, then the paid campaign."""
        model, made = self.model, self.made
        model.reply(ToolCall("ProposeSalesQuote", QUOTE, "quote"), when=a_new_ask)
        model.reply(said(QUOTED, "quoted"), when=after("quote"))
        model.reply(
            ToolCall(
                "FindProspectCompanies",
                {
                    "name": "US Series A fintechs",
                    "industries": ["Financial Services"],
                    "keywords": ["fintech"],
                    "hq_countries": ["US"],
                    "funding_stages": ["Series A"],
                    "most": 10,
                },
                "companies",
            ),
            when=paid,
        )
        people: Json = {
            "name": WHO,
            "titles": ["Head of Sales", "VP Sales"],
            "departments": ["Sales & Business Development"],
        }
        model.reply(
            ToolCall("FindProspects", people, "people"),
            when=after(
                "companies", lambda found: people.update(companies=found["company_list_id"])
            ),
        )
        emails: Json = {}
        planned: Json = {
            "name": WHO,
            "mode": "send",
            "audience": WHO,
            "desired_count": 3,
            "requirements": ["email", "draft", "sending"],
            "schedule": "now",
            "send_window": WINDOW,
            "sequence": SEQUENCE,
        }

        def listed(found: Json) -> None:
            emails.update(list=found["list_id"])
            planned.update(prospect_list_id=found["list_id"])

        model.reply(ToolCall("FindProspectEmails", emails, "emails"), when=after("people", listed))
        model.reply(
            ToolCall("UpdateCampaign", {"action": "create", "plan": planned}, "plan"),
            when=after("emails"),
        )
        previous = "plan"
        for n, (found, _) in enumerate(PEOPLE[:3], 1):
            for step in SEQUENCE:
                at = found["experiences"][0]["company_name"]
                draft: Json = {
                    "action": "draft",
                    "expected_revision": 1,
                    "sequence_step_id": step["id"],
                    "subject": step["subject"].replace("{company}", at),
                    "body": _body(found["first_name"], at, step["id"]),
                }

                def fill(read: Json, draft: Json = draft, n: int = n) -> None:
                    made.update(read.get("campaign") or {})
                    draft.update(campaign_id=made["id"], person_id=f"{emails['list']}:{n}")

                call = f"draft-{n}-{step['id']}"
                model.reply(
                    ToolCall("UpdateCampaignPerson", draft, call), when=after(previous, fill)
                )
                previous = call
        launch: Json = {"expected_revision": 1}
        model.reply(
            ToolCall("LaunchCampaign", launch, "launch"),
            when=after(previous, lambda _: launch.update(campaign_id=made["id"])),
        )
        model.reply(said(LAUNCHED), when=after("launch"))

    def evidence(self) -> Json:
        """What the scripted model was given and asked, and every request to the fake suppliers."""
        runs = [body for body in self.model.requests if body.get("tools")]
        outputs = {
            item["call_id"]: json.loads(item["output"])
            for body in runs
            for item in conversation(body)
            if item.get("type") == "function_call_output"
        }
        prompt = str(runs[0].get("instructions", "")) if runs else ""
        with closing(connect()) as database:
            sessions = [row[0] for row in database.execute("SELECT id FROM sessions")]
            offered = sorted(
                {
                    str(tool["name"])
                    for session_id in sessions
                    for tool in frozen_tool_catalog(database, session_id)
                }
            )
        return {
            "label": LABEL,
            "model_kind": "scripted FakeOpenAI; no live model judgment",
            # The chat's frozen tool catalog, Atlas's own service among it.
            "atlas_tools_offered": [name for name in offered if name in ATLAS_SERVICE],
            # What the system prompt says of Atlas's own service (ticket 11).
            "prompt_says": [line for line in prompt.splitlines() if "paid sales service" in line],
            "tool_outputs": outputs,
            "run_calls": len(self.model.requests),
            "side_calls": len(self.model.side_requests),
            "blitz_requests": [
                {"path": r.path, "body": r.body, "fake_key": r.key == BLITZ_KEY}
                for r in self.blitz.requests
            ],
            "instantly_requests": [
                {
                    "method": r.method,
                    "path": r.path,
                    "params": r.params,
                    "atlas_workspace": r.key == WORKSPACE_KEY,
                    "body": r.body,
                }
                for r in self.instantly.requests
            ],
            "mailbox_orders_placed": self.instantly.orders.placed,
        }


def _body(first: str, at: str, step: str) -> str:
    if step == "intro":
        return (
            f"Hi {first}, teams like {at} lose hours a week reconciling payouts by hand. We built a"
            " way to close that gap in a day. Worth a 15-minute look next week?"
        )
    return f"Hi {first}, one more nudge on payouts at {at}: happy to send a two-minute walkthrough."


def switched_on(fixture: Fixture) -> None:
    """Stackless as ticket 11 says a server offers it: the Blitz key (fake) in this process's
    environment, the price list and Blitz share in config.yaml, and the Profile's Atlas-supplied
    Instantly workspace (fake), saved as `atlas instantly-workspace set` saves it."""
    os.environ[KEY_NAME] = BLITZ_KEY
    config = paths.config_file()
    before = config.read_text() if config.is_file() else ""
    if "price_list:" not in before:
        config.write_text(before + ("" if not before or before.endswith("\n") else "\n") + CONFIG)
    fixture.instantly.add_workspace(
        "ws-atlas-verification", "Atlas · Verification", key=WORKSPACE_KEY
    )
    with closing(connect()) as database:
        asyncio.run(
            save_workspace(
                database,
                WORKSPACE_KEY,
                http=httpx.AsyncClient(transport=fixture.instantly),
                now=time.time(),
            )
        )
    fixture.instantly.requests.clear()


def app_factory() -> FastAPI:
    """Refuse a non-run profile before starting the real API on scripted collaborators."""
    home = paths.atlas_home().resolve()
    verify_root = Path(__file__).resolve().parents[3] / ".verify"
    if home.name != "home" or home.parent.parent != verify_root:
        raise ValueError("This fixture requires a driver-owned .verify/<run>/home profile.")
    fixture = Fixture()
    switched_on(fixture)
    blocked = httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(503)))
    app = create_app(
        openai=fixture.model.client(),
        providers=Providers(fixture.instantly.provider(), public_http=blocked),
        blitz=fixture.blitz.client(),
        learn_your_voice=False,
        run_briefs=False,
        own_work={"page_changes"},
        look_every=0.5,
    )

    @app.get("/verification/evidence")
    async def evidence(request: Request) -> JSONResponse:
        if request.headers.get("authorization") != "Bearer dev":
            return JSONResponse({"error": "Unauthorized"}, status_code=401)
        return JSONResponse(fixture.evidence())

    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    args = parser.parse_args()
    uvicorn.run(app_factory(), host="127.0.0.1", port=args.port, access_log=False)
