"""Isolated real API on scripted model/provider transports; no live provider or profile reads."""

import argparse
import atexit
import hashlib
import hmac
import json
import logging
import sys
import time
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Any

import httpx
import uvicorn
from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from starlette.responses import JSONResponse

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

import card_tour  # beside this file, on the path as the script's own folder
import comeback_scenario  # beside this file, on the script's path
import fixture_computer  # beside this file, on the script's path
import fixture_vault  # beside this file, on the script's path
import held_last_call  # beside this file, on the script's path
import injected_mail  # beside this file, on the script's path
import live_drive  # beside this file, on the script's path
import lost_slack  # beside this file, on the script's path
import productivity_computer_time  # beside this file, on the script's path
import productivity_mail  # beside this file, on the script's path
import productivity_memory  # beside this file, on the script's path
import productivity_scenarios  # beside this file, on the script's path
import quiet_wake  # beside this file, on the script's path
import seeded_link  # beside this file, on the script's path
import send_across_restart  # beside this file, on the script's path
import send_it_myself  # beside this file, on the script's path
import stale_drafts  # beside this file, on the script's path
import take_over_chat  # beside this file, on the script's path
import web_found  # beside this file, on the script's path
from fixture_model import scripted_model  # beside this file, on the script's path
from productivity_scenarios import Scenario  # beside this file, on the script's path

from atlas import paths
from atlas.api.app import create_app
from atlas.harness.agent import utc_now
from atlas.integrations.cloud_computer_config import save_cloud_computer
from atlas.integrations.oauth import OAuthApp
from atlas.integrations.providers import Provider, Providers
from atlas.integrations.tavily import Tavily
from atlas.integrations.tokens import write_private
from atlas.store import connections, observations
from atlas.store.db import connect
from tests.api.open_item_writes import file_call
from tests.api.test_ws_linear import Linear
from tests.fakes.fake_cloud_computer import KEY
from tests.fakes.fake_link import FakeLink
from tests.fakes.fake_openai import Hold, Part, ToolCall
from tests.fakes.fake_slack import FakeSlack
from tests.fakes.google_data import Mail
from tests.fakes.reviewer import ANSWER_TOOL
from tests.fakes.side_calls import (
    is_auto_review_call,
    is_title_call,
)

ROUTE = "c" * 32
TEAM = "11111111-1111-4111-8111-111111111111"
ISSUE = "22222222-2222-4222-8222-222222222222"
SECRET = "verification-webhook-secret"
ADDRESS = "rep@verification.example"
PILOT_ITEM = "Progress the customer pilot through proposal and acceptance."
# The rule Auto Review suggests for `issue-after-send`'s held issue.
ISSUE_RULE = "File Linear issues for the user's pilots"
ISSUE_BLOCKED = "Nobody asked for a new Linear issue. The Acme team sees it."


class RepsLinear(Linear):
    """The tests' Linear, signed in as the run's rep: its viewer is the rep's own address, never
    Priya, whom the sample world's contacts (`$V seed`) name as a customer."""

    down = False

    def answer(self, request: httpx.Request) -> httpx.Response:
        if self.down and request.url.path == "/graphql":
            return httpx.Response(503, json={"errors": [{"message": "Linear is unavailable."}]})
        response = super().answer(request)
        if request.url.path != "/graphql" or "viewer" not in json.loads(request.content)["query"]:
            return response
        given = response.json()
        given["data"]["viewer"].update(email=ADDRESS, name="Verification Rep")
        return httpx.Response(200, json=given)


class Fixture:
    def __init__(self) -> None:
        self.model = scripted_model()
        self.linear = RepsLinear()
        # A send can land and then hold its answer (`hold-landed-send`).
        self.google = send_across_restart.LandingGoogle(utc_now)
        self.slack = FakeSlack(self.clock)
        # The cloud computer and its machine broker, started with the engine (`app_factory`).
        self.cloud: fixture_computer.CloudFixture | None = None
        self.title_hold: Hold | None = None
        self.answer_hold: Hold | None = None
        # A chat draft's turn held on its last model call (`hold-draft-turn`).
        self.last_call_hold: Hold | None = None
        # The run's folder (the profile's parent), where what a restart forgets is kept.
        self.run_folder = paths.atlas_home().resolve().parent
        self.drawing_hold: Hold | None = None
        self.action_hold: Hold | None = None
        self.forget_hold: Hold | None = None
        self.brief_hold: Hold | None = None
        self.check_hold: Hold | None = None
        # The Wake-up `item-run` holds mid-turn, released by `release-item-run`.
        self.item_hold: Hold | None = None
        self.forget_refused = False
        self.address = ADDRESS
        self.connection = ""
        self.sequence = 0
        # How far the engine's clock runs ahead (`clock`): a chat card's 30 minutes, at once; as
        # far as the engine before a restart left it.
        self.ahead = productivity_scenarios.saved_ahead()
        # The synthetic web `fixture web-found` switches on.
        self.web_on = False
        self.google.accept_code("verification-google-code", ADDRESS, name="Verification Rep")
        self.google.mailbox(ADDRESS).add(
            Mail(
                "pilot-thread",
                "Customer <customer@example.test>",
                "Pilot proposal",
                text=(
                    "Please prepare a proposal for 12 seats. "
                    "Current pricing must come from the rep."
                ),
                to=ADDRESS,
                received=int(time.time() * 1000),
            )
        )
        card_tour.calendar(self.google, ADDRESS, datetime.now(UTC))
        # The hourly tidy-up runs only when `fixture tidy-up` asks.
        stale_drafts.tidy_up_on_demand()
        # Collaborator calls stay quiet.
        self.model.fallback_reply(
            "Connected source assessed quietly.",
            when=lambda body: "What changed: connection.ready" in str(body.get("input")),
        )
        self.model.fallback_reply('{"title": "Pilot outcome"}', when=is_title_call)
        productivity_memory.quiet_upkeep(self.model)
        # Dana's shared document (`live_drive`, `fixture doc-watch`) and a quiet Wake-up for it.
        self.document = live_drive.SharedDocument(self.google, ADDRESS)
        self.model.fallback_reply(
            "Read the shared document's comments.",
            when=lambda body: "google.drive" in str(body.get("input")),
        )

    def reply(self, *parts: Part) -> None:
        """Lifecycle replies belong to this issue event, even during connection assessment."""
        description = self.linear.description
        self.model.reply(
            *parts,
            when=lambda body: any(
                "What changed: linear.issue ·" in str(part.get("content", ""))
                and description in str(part.get("content", ""))
                for part in body.get("input", [])
                if part.get("role") == "user"
            ),
        )

    def model_fails(self, status: int, words: str) -> dict[str, object]:
        """The next run's model call carrying `words` (a press's or a chat's; never a side call
        such as a title or the said-words classifier, which have no tools) answers HTTP `status`:
        402 is out of credit (Atlas's model off), 429 busy, 504 too slow, 400 a request it won't
        take."""
        self.model.fail(
            status,
            message="Insufficient Balance" if status == 402 else None,
            when=lambda body: bool(body.get("tools")) and words in json.dumps(body.get("input")),
        )
        return {"status": status, "words": words}

    def press_answers(self, words: str, answer: str) -> dict[str, object]:
        """The next run's model call carrying `words` (a press's, as `model_fails` matches it)
        answers `answer`, written as the model writes it: `[to type]` or `[to read]` first when the
        press should say what kind of answer it is."""
        self.model.reply(
            answer,
            when=lambda body: bool(body.get("tools")) and words in json.dumps(body.get("input")),
        )
        return {"words": words, "answer": answer}

    def item(self) -> dict[str, Any]:
        # Found by its text: a write's block names no goal key, so the engine makes one from it.
        for request in reversed(self.model.requests):
            for part in reversed(request.get("input", [])):
                if part.get("type") == "function_call_output":
                    result = json.loads(part["output"])
                    if (
                        isinstance(result, dict)
                        and result.get("item", {}).get("text") == PILOT_ITEM
                    ):
                        return result["item"]
        raise ValueError("The scripted run has not retained its private outcome yet.")

    def clock(self) -> datetime:
        """The engine's clock: now, `ahead` of it (the `clock` scenario sets it)."""
        return utc_now() + self.ahead

    def script(self, name: str, given: dict[str, Any]) -> dict[str, object]:
        """Do the scenario `name` with the posted body `given`: one that changes the Linear issue
        answers with the webhook delivery the driver posts; any other answers what it did."""
        scenario = self.scenarios().get(name)
        if scenario is not None:
            return scenario(self, given)
        change = self.changes().get(name)
        if change is None:
            raise ValueError(
                "Choose " + ", ".join(sorted([*self.scenarios(), *self.changes()])) + "."
            )
        change()
        return self.delivery()

    def scenarios(self) -> dict[str, Scenario]:
        """The scenarios that change no Linear issue, by name."""
        return {
            **productivity_scenarios.SCENARIOS,
            **comeback_scenario.SCENARIOS,
            **productivity_memory.SCENARIOS,
            **live_drive.controls(self.document, self.clock),
            "lost-slack-prepare": lambda _fixture, _given: lost_slack.prepare(self.slack),
            "lost-slack-bind": lambda _fixture, given: lost_slack.bind(str(given["connection_id"])),
            "lost-slack-restore": lambda _fixture, _given: lost_slack.restore(self.slack),
            "model-fails": lambda _fixture, given: self.model_fails(
                int(given["status"]), str(given["words"])
            ),
            "press-answers": lambda _fixture, given: self.press_answers(
                str(given["words"]), str(given["answer"])
            ),
            "lost-slack-chat-draft": lambda _fixture, given: lost_slack.chat_draft(
                self.model, str(given["words"])
            ),
            "bind": lambda _fixture, given: self.bind(str(given["connection_id"])),
            "cards": lambda _fixture, _given: self.cards(),
            "computer": lambda _fixture, given: self.computer(str(given.get("action"))),
            # A chat's deletion held at the cloud computer's removal of one of its tasks, after
            # `comebacks.leaving` and the task's Stop (features/comebacks.md, Deleted mid-way).
            "hold-cleanup": lambda _fixture, given: self.pretend_computer().hold_cleanup(
                str(given["task"])
            ),
            "release-cleanup": lambda _fixture, _given: self.pretend_computer().release_cleanup(),
            "issue-after-send": lambda _fixture, _given: self.issue_after_send(),
            "linear-down": lambda _fixture, _given: self.linear_answers(down=True),
            "linear-up": lambda _fixture, _given: self.linear_answers(down=False),
            "resume": lambda _fixture, _given: self.resume(),
            "release-item-run": lambda _fixture, _given: self.release_item_run(),
            "read-private": lambda _fixture, _given: self.read_private(),
            "web-found": lambda _fixture, _given: self.web_found(),
            **{name: partial(self.release, name) for name in card_tour.HOLDS},
            **{
                name: lambda _fixture, _given, scenario=scenario: scenario(self)
                for name, scenario in productivity_computer_time.SCENARIOS.items()
            },
            **{
                name: lambda _fixture, _given, scenario=scenario: scenario(self)
                for name, scenario in held_last_call.SCENARIOS.items()
            },
            **{
                name: lambda _fixture, _given, scenario=scenario: scenario(self)
                for name, scenario in send_across_restart.SCENARIOS.items()
            },
            **{
                name: lambda _fixture, _given, scenario=scenario: scenario(self.pretend_computer())
                for name, scenario in fixture_vault.SCENARIOS.items()
            },
        }

    def changes(self) -> dict[str, Callable[[], None]]:
        """The scenarios that change the Linear issue and script the run its event wakes."""
        return {
            **{name: partial(self.change, words) for name, words in card_tour.EVENTS.items()},
            **{name: partial(self.own_reply, words) for name, words in OWN_REPLIES.items()},
            **{name: partial(self.own_send, words) for name, words in OWN_SENDS.items()},
            "own-invite": self.own_invite,
            "own-follow-up": self.own_follow_up,
            "proposal": self.proposal,
            "complete": self.complete,
            "quiet": self.quiet,
            "item-run": self.item_run,
            "item-run-again": self.item_run_again,
        }

    def delivery(self) -> dict[str, object]:
        """The signed webhook delivery of the Linear issue's update, numbered in turn."""
        self.sequence += 1
        raw = json.dumps(
            {
                "organizationId": "org-one",
                "webhookTimestamp": int(time.time() * 1000),
                "type": "Issue",
                "action": "update",
                "data": {"id": ISSUE, "teamId": TEAM},
            }
        )
        return {
            "route": ROUTE,
            "raw": raw,
            "delivery": str(self.sequence),
            "signature": hmac.new(SECRET.encode(), raw.encode(), hashlib.sha256).hexdigest(),
        }

    def bind(self, connection_id: str) -> dict[str, object]:
        self.connection = connection_id
        write_private(
            paths.credentials_dir() / ("linear-event-" + ROUTE + ".json"),
            {
                "connection_id": self.connection,
                "routine_id": "",
                "revision": 1,
                "team_id": TEAM,
                "actions": ["update"],
                "secret": SECRET,
                "ambient": True,
            },
        )
        return {"bound": True, "route": ROUTE}

    def cards(self) -> dict[str, object]:
        card_tour.queue(self.model, address=ADDRESS, issue=ISSUE, team=TEAM)
        send_it_myself.queue(self.model)
        quiet_wake.queue(self.model)
        return {"queued": "cards"}

    def computer(self, action: str) -> dict[str, object]:
        """`fixture computer sleep|idle|state` (fixture_computer.py)."""
        if self.cloud is None:
            raise ValueError("The fixture's cloud computer hasn't started.")
        return self.cloud.control(action)

    def pretend_computer(self) -> fixture_computer.SleepingComputer:
        """The pretend cloud computer's service, for `fixture_vault.SCENARIOS`."""
        if self.cloud is None:
            raise ValueError("The fixture's cloud computer hasn't started.")
        return self.cloud.computer

    def linear_answers(self, *, down: bool) -> dict[str, object]:
        """Linear answers 503 until it is up again (a restarted engine's Linear is up)."""
        self.linear.down = down
        return {"linear": "answers 503" if down else "answers again"}

    def release(self, name: str, _fixture: object, _given: object) -> dict[str, object]:
        """Let go of the turn `card_tour.HOLDS` holds under `name` (`release-work`, ...)."""
        card_tour.HOLDS[name].release()
        return {"released": name}

    def research(self, request: httpx.Request) -> httpx.Response:
        """Atlas's web search: refused until `fixture web-found`, then the synthetic web."""
        if not self.web_on:
            return httpx.Response(503, json={"error": "No synthetic web until web-found."})
        return injected_mail.web(request)

    def web_found(self) -> dict[str, object]:
        self.web_on = True
        return web_found.switch_on(self.model)

    def read_private(self) -> dict[str, object]:
        self.model.reply(
            ToolCall(
                "UpdateOpenItems",
                {"action": "read", "query": "verification-pilot", "include_closed": True},
            )
        )
        self.model.reply(
            card_tour.say("The private outcome status has been inspected.", end_turn=True)
        )
        return {"queued": "read-private"}

    def change(self, description: str) -> None:
        self.linear.description = description

    def quiet(self) -> None:
        self.linear.description = "Routine formatting changed; no work or decision remains."
        self.reply("PRIVATE: no useful change; quiet is allowed.")

    def item_run(self) -> None:
        """A Linear change on the pilot's issue whose Wake-up holds mid-turn until
        `release-item-run`, so a later change on the same Open item waits for it at pickup."""
        self.linear.description = "The customer moved the pilot kickoff to Monday."
        self.item_hold = Hold()
        self.reply(self.item_hold, "The kickoff move is read; nothing needs the user.")

    def item_run_again(self) -> None:
        """A second change on the pilot's issue while `item-run`'s Wake-up holds: it is admitted
        with the pilot's Open item and starts only once that run ends."""
        self.linear.description = "The customer added two seats to the pilot."
        self.reply("The extra seats are read after the kickoff move; nothing needs the user.")

    def release_item_run(self) -> dict[str, object]:
        if self.item_hold is None:
            raise ValueError("Post item-run first.")
        self.item_hold.release()
        return {"released": "item-run"}

    def issue_after_send(self) -> dict[str, object]:
        """The tour's pilot chat, woken once its email has gone, files a Linear issue for the
        kickoff, which Auto Review holds on its own card with a rule to save: an Auto Review card
        in a turn Atlas started itself, which expires once nobody answers it for 30 minutes and
        then offers Always allow next time (`chat_approvals.expire`, `expired_cards`; `clock`
        brings the 30 minutes on at once)."""
        pilot = card_tour.holding(card_tour.CHATS["send"])

        def after_send(body: dict[str, Any]) -> bool:
            sent = "pressed Send on your email draft" in json.dumps(body.get("input"))
            return pilot(body) and sent

        issue = {
            "request_id": "tour-issue-after-send",
            "fields": {"title": "Acme pilot kickoff prep", "teamId": TEAM},
        }
        # Blocked, the call is made again asking for the user's approval, as Auto Review's
        # reminder says (`auto_review_gate.REMINDER`).
        retry = {**issue, "request_approval": True, "block_reason": ISSUE_BLOCKED}
        self.model.reply(ToolCall("CreateLinearIssue", issue), when=after_send)
        self.model.reply(ToolCall("CreateLinearIssue", retry), when=after_send)
        self.model.reply(
            card_tour.say("Sent. The kickoff issue waits for your yes.", end_turn=True),
            when=after_send,
        )
        # A review answers only replies routed by its own matcher, or a fallback.
        self.model.fallback_reply(
            ToolCall(
                ANSWER_TOOL,
                {
                    "blocked_effect": "outbound_or_binding_external_effect",
                    "who_sees_it": "the Acme team in Linear",
                    "outbound_authorization": "unauthorized_destination",
                    "decision": "BLOCK",
                    "reason": ISSUE_BLOCKED,
                    "proposed_allow_rule": ISSUE_RULE,
                },
            ),
            when=lambda body: (
                is_auto_review_call(body) and "tour-issue-after-send" in json.dumps(body)
            ),
        )
        return {"queued": "issue-after-send"}

    def own_reply(self, description: str) -> None:
        """A Linear change whose run, Atlas's own work, proposes the same reply on the customer's
        thread; once its card is decided (or refused) the run ends quietly."""
        self.linear.description = description
        self.reply(
            ToolCall(
                "DraftExternalMessage",
                {
                    "platform": "email",
                    "account": ADDRESS,
                    "thread_id": "pilot-thread",
                    "to": ["customer@example.test"],
                    "body": "Hi,\n\nThe 12-seat pilot proposal is on its way this week.",
                },
            )
        )
        self.reply("Nothing more to do on this change.")

    def own_follow_up(self) -> None:
        """The quote the user sent Priya, unanswered, and a Linear change whose run, Atlas's own
        work, drafts the nudge on it: a reply answering the user's own email (ESO-287)."""
        productivity_mail.sent_quote(self.google)
        self.linear.description = "Priya hasn't answered the Acme renewal quote in a week."
        self.reply(ToolCall("DraftExternalMessage", productivity_mail.QUOTE_NUDGE))
        self.reply("Nothing more to do on this change.")

    def own_send(self, description: str) -> None:
        """A Linear change whose run, Atlas's own work, sends the customer a new email (no thread)
        directly; once it went, or was found already sent, the run ends quietly."""
        self.linear.description = description
        self.reply(
            ToolCall(
                "SendEmail",
                {
                    "account": ADDRESS,
                    "to": ["customer@example.test"],
                    "subject": "Pilot proposal timing",
                    "body": "Hi,\n\nThe 12-seat pilot proposal reaches you by Friday.",
                },
            )
        )
        self.reply("Nothing more to do on this change.")

    def own_invite(self) -> None:
        """A Linear change whose run, Atlas's own work, invites the customer to a pilot call ten
        minutes from the engine's clock; once its card is decided the run ends quietly."""
        self.linear.description = "The customer asked for a quick pilot call today."
        starts = self.clock() + timedelta(minutes=10)
        invite = {
            "action": "create",
            "account": ADDRESS,
            "title": "Pilot call",
            "start": starts.isoformat(),
            "end": (starts + timedelta(minutes=30)).isoformat(),
            "attendees": ["customer@example.test"],
        }
        self.reply(ToolCall("EditCalendarEvent", invite))
        self.reply("Nothing more to do on this change.")

    def proposal(self) -> None:
        self.linear.description = (
            "Customer requested a pilot proposal; current pricing is required."
        )
        self.reply(ToolCall("ReadEmailThread", {"account": ADDRESS, "thread_id": "pilot-thread"}))
        self.reply(ToolCall("UpdateOpenItems", {"action": "read", "query": "verification-pilot"}))
        self.reply(
            ToolCall(
                "UpdateOpenItems",
                # Written as the tool takes it now, a write of the item's file (`file_call`).
                file_call(
                    {
                        "action": "add",
                        "goal_key": "verification-pilot",
                        "text": PILOT_ITEM,
                        "done_when": "Customer pilot acceptance is verified.",
                        "next": "Prepare the proposal using current pricing.",
                        "waiting_on": "user",
                        "check_at": time.time() + 86400,
                        "source_refs": [
                            {
                                "source": "linear.issue",
                                "connection_id": self.connection,
                                "resource": ISSUE,
                            }
                        ],
                        "evidence": (
                            "Current issue and actual customer email request a 12-seat proposal."
                        ),
                    }
                ),
            )
        )
        # Off a chat a question is a card of options (AskUserQuestion), never a file request.
        self.reply(
            ToolCall(
                "AskUserQuestion",
                {
                    "heading": "Pilot proposal pricing",
                    "happened": "The 12-seat proposal outline is ready; only its pricing is open.",
                    "questions": [
                        {
                            "question": "Which pricing should the pilot proposal use?",
                            "options": ["Our current list price", "Wait for my new pricing"],
                        }
                    ],
                },
            )
        )

    def resume(self) -> dict[str, object]:
        item = self.item()
        self.reply(
            ToolCall(
                "UpdateOpenItems",
                file_call(
                    {
                        "action": "advance",
                        "id": item["id"],
                        "expected_revision": item["revision"],
                        "text": "The proposal is prepared; customer acceptance remains pending.",
                        "next": (
                            "Review the prepared proposal, then follow actual customer acceptance."
                        ),
                        "waiting_on": "user",
                        "check_at": time.time() + 86400,
                        "evidence": "The user chose the current list price for the 12 seats.",
                    }
                ),
            )
        )
        self.reply(
            ToolCall(
                "PublishResultCard",
                {
                    "title": "Pilot proposal ready",
                    "open_item": item["id"],
                    "text": (
                        "Prepared at your current list price for 12 seats. "
                        "Ready for your review; nothing sent. Customer acceptance remains open."
                    ),
                    "category": "grow",
                    "reason": (
                        "The proposal can advance the existing customer opportunity; "
                        "no revenue is claimed."
                    ),
                },
            )
        )
        return {"queued": "resume"}

    def complete(self) -> None:
        item = self.item()
        self.linear.description = (
            "The customer independently accepted the pilot and signed; acceptance is verified."
        )
        self.reply(ToolCall("UpdateOpenItems", {"action": "read", "query": "verification-pilot"}))
        self.reply(
            ToolCall(
                "UpdateOpenItems",
                file_call(
                    {
                        "action": "resolve",
                        "id": item["id"],
                        "expected_revision": item["revision"],
                        "resolution": "fulfilled",
                        "evidence": (
                            "Current issue confirms the customer independently accepted "
                            "and signed the pilot."
                        ),
                    }
                ),
            )
        )
        self.reply("The independently completed outcome is resolved privately.")


# Atlas's own work proposing one reply on the pilot thread, each on its own Linear change: the
# first, again after the user dismissed it, and after the customer wrote again
# (features/approvals.md, dismissed-stays).
OWN_REPLIES = {
    "own-reply": "The customer is waiting on a reply about the pilot proposal.",
    "own-reply-again": "Still no reply has gone to the customer about the pilot proposal.",
    "own-reply-newer": "The customer followed up on the pilot proposal.",
}

# Two Wake-ups of Atlas's own, each sending the customer the same new email: it goes once.
OWN_SENDS = {
    "own-send": "The customer asked when the pilot proposal arrives.",
    "own-send-again": "The customer's question on the pilot proposal's timing is still open.",
}


def _authorized(request: Request) -> bool:
    return request.headers.get("authorization") == "Bearer dev"


def _pending() -> dict[str, object]:
    """How many connections Atlas hasn't assessed yet, and how many app events wait."""
    with closing(connect()) as database:
        accounts = [
            account
            for account in connections.list_connections(database)
            if account.state == "connected"
        ]
        unreviewed = sum(
            not database.execute(
                "SELECT 1 FROM source_bootstraps WHERE connection_id=? AND grants=?",
                (account.id, observations.grants_of(account)),
            ).fetchone()
            for account in accounts
        )
        waiting = observations.pending(database, [account.id for account in accounts])
    return {"connections": unreviewed, "observations": len(waiting)}


def _evidence(fixture: Fixture) -> dict[str, object]:
    """What the scripted collaborators were asked and did, for the run's proof."""
    return {
        "model_kind": "scripted FakeOpenAI; no live model judgment",
        "slack": lost_slack.evidence(fixture.slack),
        "requests": fixture.model.requests,
        "side_requests": fixture.model.side_requests,
        "calendar": jsonable_encoder(
            {
                "events": fixture.google.calendar(ADDRESS).events,
                "changes": fixture.google.calendar(ADDRESS).changes,
            }
        ),
        "linear_reads": [
            json.loads(request.content)
            for request in fixture.linear.requests
            if request.url.path == "/graphql"
        ],
        "sent_messages": [
            {
                "to": str(message.message["To"]),
                "subject": str(message.message["Subject"]),
                "body": message.body(),
            }
            for message in fixture.google.sent(ADDRESS)
        ],
        "gmail_sends": [
            str(request.url)
            for request in fixture.google.requests
            if request.method == "POST" and request.url.path.endswith("/messages/send")
        ],
        "google_reads": [
            {"method": request.method, "url": str(request.url)}
            for request in fixture.google.requests
        ],
        "cloud_computer_paths": fixture.cloud.computer.paths() if fixture.cloud else [],
        # Each private fill's site and fields, never their values (`fixture_vault`).
        "private_fills": [
            {
                "origin": request.body["origin"],
                "fields": [
                    {key: value for key, value in field.items() if key != "value"}
                    for field in request.body["fields"]
                ],
            }
            for request in (fixture.cloud.computer.asked() if fixture.cloud else [])
            if request.path == "/browser/fill-private"
        ],
    }


def app_factory() -> FastAPI:
    """Refuse a non-run profile before starting the real API on scripted collaborators."""
    home = paths.atlas_home().resolve()
    verify_root = Path(__file__).resolve().parents[3] / ".verify"
    if home.name != "home" or home.parent.parent != verify_root:
        raise ValueError("This fixture requires a driver-owned .verify/<run>/home profile.")
    fixture = Fixture()
    # Started again after `restart engine`: the fake Google and the wake's reply as they stood.
    send_across_restart.restore(fixture.google, fixture.model, fixture.run_folder)
    # The pretend cloud computer (its address reaches nothing) behind the real machine broker:
    # stuck cards offer Take over, and it sleeps and wakes as the driver says (`fixture computer`).
    save_cloud_computer("http://cloud-computer.invalid:8790", KEY)
    fixture.cloud = fixture_computer.CloudFixture()
    # The engine closes its own client; the broker's thread, socket and folder end with the process.
    atexit.register(fixture.cloud.broker.close)
    fixture_computer.browsing_chats(fixture.model, fixture.cloud.computer)
    fixture_vault.vault_chats(fixture.model, fixture.cloud.computer)
    comeback_scenario.script(fixture.model, fixture.clock, address=ADDRESS, issue=ISSUE)
    send_it_myself.page(fixture.cloud.computer)
    take_over_chat.take_over_chats(fixture.model, fixture.cloud.computer)
    linear_app = OAuthApp(
        "linear",
        "Linear",
        "client",
        "secret",
        "https://linear.app/oauth/authorize",
        "https://api.linear.app/oauth/token",
        ("read", "write"),
    )
    blocked = httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(503)))
    # The Link the sample world's Link purchase waits in (`$V seed`, `seeded_link.py`).
    link = FakeLink(fixture.clock)
    seeded_link.stand_in(link)
    app = create_app(
        openai=fixture.model.client(),
        clock=fixture.clock,
        cloud_computer=fixture.cloud.client,
        providers=Providers(
            Provider(
                linear_app, httpx.AsyncClient(transport=httpx.MockTransport(fixture.linear.answer))
            ),
            fixture.google.provider(),
            fixture.slack.provider(),
            link.provider(),
            public_http=blocked,
        ),
        # Offered only once `fixture web-found` gives the engine a key (`web_found`).
        web=Tavily("verification-unavailable", transport=httpx.MockTransport(fixture.research)),
        observe_sources=True,
        learn_your_voice=False,
        run_briefs=False,
        own_work={"page_changes", "tidy_up", "memory_upkeep", "lessons_review", "trace_copy"},
        look_every=0.1,
    )

    verification_routes(app, fixture)
    return app


def verification_routes(app: FastAPI, fixture: Fixture) -> None:
    """Attach authenticated fixture controls and evidence to the real engine."""

    @app.post("/verification/scenario")
    async def scenario(request: Request) -> JSONResponse:
        if not _authorized(request):
            return JSONResponse({"error": "Unauthorized"}, status_code=401)
        given = await request.json()
        try:
            return JSONResponse(fixture.script(str(given["scenario"]), given))
        except ValueError as error:
            return JSONResponse({"error": str(error)}, status_code=400)

    @app.get("/verification/pending")
    async def pending(request: Request) -> JSONResponse:
        if not _authorized(request):
            return JSONResponse({"error": "Unauthorized"}, status_code=401)
        return JSONResponse(_pending())

    @app.get("/verification/evidence")
    async def evidence(request: Request) -> JSONResponse:
        if not _authorized(request):
            return JSONResponse({"error": "Unauthorized"}, status_code=401)
        return JSONResponse(_evidence(fixture))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    args = parser.parse_args()
    # The one-off tasks Forget everything stops or waits for, named in the engine's log, which
    # otherwise shows warnings alone.
    one_offs = logging.getLogger("atlas.one_off_tasks")
    one_offs.setLevel(logging.INFO)
    one_offs.addHandler(logging.StreamHandler())
    uvicorn.run(app_factory(), host="127.0.0.1", port=args.port, access_log=False)
