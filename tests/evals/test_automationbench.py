"""The AutomationBench eval's translations and its run of one task, on a stand-in for
AutomationBench's world (its server needs Python 3.13) and the fake OpenAI."""

import argparse
import asyncio
import base64
import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest

from evals.automationbench.gmail import Gmail
from evals.automationbench.google_calendar import GoogleCalendar
from evals.automationbench.google_files import GoogleFiles
from evals.automationbench.run import combine, shard, summary
from evals.automationbench.run_task import QUIET_LOOKS_IN_A_ROW, Outcome, run_task
from evals.automationbench.salesforce import Salesforce
from evals.automationbench.slack import Slack
from evals.automationbench.transport import BenchTransport, Call
from evals.automationbench.world import Asked, Task, World, started
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation

type Json = dict[str, Any]

USER = "agent@company.example.com"
JORDANS_EMAIL: Json = {
    "id": "msg_3001",
    "thread_id": "thr_3001",
    "from": "jordan.lee@acmecorp.example.com",
    "from_name": "Jordan Lee",
    "to": [USER],
    "cc": [],
    "subject": "Updated phone number",
    "body_plain": "My new direct line is +1-555-0101.",
    "label_ids": ["INBOX"],
    "internal_date": 1771578000000,
    "is_read": False,
}


def request(method: str, url: str, **kwargs: Any) -> httpx.Request:
    return httpx.Request(method, url, **kwargs)


def test_a_thread_read_gets_gmails_headers_and_base64url_text() -> None:
    url = "https://gmail.googleapis.com/gmail/v1/users/me/threads/thr_3001?format=full"
    text = json.dumps({"id": "thr_3001", "messages": [JORDANS_EMAIL]})

    thread = Gmail(USER).response(request("GET", url), text).json()

    [message] = thread["messages"]
    headers = {h["name"]: h["value"] for h in message["payload"]["headers"]}
    assert headers["From"] == "Jordan Lee <jordan.lee@acmecorp.example.com>"
    assert (headers["To"], headers["Subject"]) == (USER, "Updated phone number")
    assert headers["Date"] == "Fri, 20 Feb 2026 09:00:00 +0000"
    [part] = message["payload"]["parts"]
    data = part["body"]["data"]
    assert (
        base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode()
        == JORDANS_EMAIL["body_plain"]
    )
    assert (message["threadId"], message["internalDate"]) == ("thr_3001", "1771578000000")
    assert message["labelIds"] == ["INBOX", "UNREAD"]


def test_a_metadata_read_keeps_only_the_headers_it_names() -> None:
    url = (
        "https://gmail.googleapis.com/gmail/v1/users/me/messages/msg_3001"
        "?format=metadata&metadataHeaders=From&metadataHeaders=Subject"
    )

    message = Gmail(USER).response(request("GET", url), json.dumps(JORDANS_EMAIL)).json()

    assert [h["name"] for h in message["payload"]["headers"]] == ["From", "Subject"]
    assert "parts" not in message["payload"]


def test_gmails_refusal_keeps_its_status_and_the_mailbox_bookkeeping_is_answered_here() -> None:
    gmail = Gmail(USER)
    missing = json.dumps({"error": {"code": 404, "message": "Message msg_9 not found"}})
    url = "https://gmail.googleapis.com/gmail/v1/users/me/messages/msg_9"

    assert gmail.response(request("GET", url), missing).status_code == 404
    profile = gmail.answer_here(
        request("GET", "https://gmail.googleapis.com/gmail/v1/users/me/profile")
    )
    assert profile is not None and profile.json()["emailAddress"] == USER


def test_salesforce_calls_move_to_the_simulated_version_and_refusals_become_error_lists() -> None:
    salesforce = Salesforce()
    url = "https://northwind.my.salesforce.com/services/data/v67.0/queryAll"
    sent = request("GET", url, params={"q": "SELECT Id, SystemModstamp FROM Contact"})

    asked = salesforce.asked(sent)

    assert asked.url == "https://northwind.my.salesforce.com/services/data/v61.0/query"
    assert asked.params == {"q": "SELECT Id, LastModifiedDate FROM Contact"}
    answered = salesforce.response(
        sent, json.dumps({"records": [{"Id": "003BENCH0000000001"}], "totalSize": 1})
    ).json()
    assert answered["records"][0]["attributes"]["type"] == "Contact"
    refused = salesforce.response(sent, json.dumps({"error": "INVALID_FIELD: No such column"}))
    assert refused.status_code == 400
    assert refused.json() == [{"errorCode": "INVALID_FIELD", "message": "No such column"}]
    missing = salesforce.response(sent, json.dumps({"error": "Contact with id 'x' not found"}))
    assert missing.status_code == 404


def test_a_composite_graph_runs_step_by_step_with_earlier_ids_filled_in() -> None:
    asked: list[Asked] = []

    async def fetch(call: Asked) -> str:
        asked.append(call)
        return json.dumps(
            {"id": "001NEW000000000AAA", "success": True} if call.method == "POST" else {}
        )

    graph = {
        "graphs": [
            {
                "graphId": "g1",
                "compositeRequest": [
                    {
                        "method": "POST",
                        "url": "/services/data/v67.0/sobjects/Account",
                        "referenceId": "account",
                        "body": {"Name": "Nova Horizon"},
                    },
                    {
                        "method": "PATCH",
                        "url": "/services/data/v67.0/sobjects/Contact/003BENCH0000000001",
                        "referenceId": "contact",
                        "body": {"AccountId": "@{account.id}"},
                    },
                ],
            }
        ]
    }
    url = "https://northwind.my.salesforce.com/services/data/v67.0/composite/graph"

    answered = asyncio.run(Salesforce().answer(request("POST", url, json=graph), fetch)).json()

    base = "https://northwind.my.salesforce.com/services/data/v61.0/sobjects"
    assert [(a.method, a.url, a.body) for a in asked] == [
        ("POST", f"{base}/Account", {"Name": "Nova Horizon"}),
        ("PATCH", f"{base}/Contact/003BENCH0000000001", {"AccountId": "001NEW000000000AAA"}),
    ]
    [result] = answered["graphs"]
    assert result["isSuccessful"]
    statuses = [step["httpStatusCode"] for step in result["graphResponse"]["compositeResponse"]]
    assert statuses == [201, 204]


def test_a_real_orgs_organization_and_stages_are_answered_here() -> None:
    query = "https://northwind.my.salesforce.com/services/data/v67.0/query"
    stages = Salesforce().answer_here(
        request("GET", query, params={"q": "SELECT ApiName FROM OpportunityStage"})
    )
    assert stages is not None
    assert "Closed Won" in [r["ApiName"] for r in stages.json()["records"]]
    contacts = request("GET", query, params={"q": "SELECT Id FROM Contact"})
    assert Salesforce().answer_here(contacts) is None


def test_a_range_naming_a_whole_sheet_gets_its_cells() -> None:
    url = "https://sheets.googleapis.com/v4/spreadsheets/ss_1/values:batchGet"
    sent = request("GET", url, params=[("ranges", "'Rates'"), ("ranges", "Tiers!A1:C9")])

    assert GoogleFiles().asked(sent).params == {"ranges": ["'Rates'!A:ZZ", "Tiers!A1:C9"]}


def test_slack_reads_go_as_get_and_refusals_and_search_matches_take_slacks_shape() -> None:
    slack = Slack("UBENCH0USER")
    history = request(
        "POST", "https://slack.com/api/conversations.history", data={"channel": "CGENERAL"}
    )
    post = request("POST", "https://slack.com/api/chat.postMessage", data={"channel": "C1"})
    own = request("POST", "https://slack.com/api/users.info", data={"user": "UBENCH0USER"})

    assert slack.asked(history) == Asked(
        "GET", "https://slack.com/api/conversations.history", {"channel": "CGENERAL"}
    )
    assert slack.asked(post).method == "POST"
    assert not slack.owns(own)
    assert not slack.owns(request("POST", "https://slack.com/api/auth.test"))
    refused = slack.response(post, json.dumps({"ok": False, "error": "Channel 'C1' not found"}))
    assert refused.json() == {"ok": False, "error": "channel_not_found"}
    search = request("POST", "https://slack.com/api/search.messages", data={"query": "deal"})
    found = {"ok": True, "messages": {"matches": [{"channel": "CGENERAL", "text": "deal"}]}}
    [match] = slack.response(search, json.dumps(found)).json()["messages"]["matches"]
    assert match["channel"] == {"id": "CGENERAL", "name": "CGENERAL"}


def test_calendar_answers_are_unwrapped_into_googles_items_with_a_primary_calendar() -> None:
    calendar = GoogleCalendar(USER)
    base = "https://www.googleapis.com/calendar/v3"
    listed = {"success": True, "calendars": [{"id": "cal_primary", "description": None}]}
    event = {
        "id": "e1",
        "summary": "Standup",
        "start": {"dateTime": "2026-02-21T15:00:00+00:00", "date": None},
        "end": {"dateTime": "2026-02-21T15:30:00+00:00"},
        "organizer": None,
    }

    calendars = calendar.response(
        request("GET", f"{base}/users/me/calendarList"), json.dumps(listed)
    ).json()
    events = calendar.response(
        request("GET", f"{base}/calendars/cal_primary/events"),
        json.dumps({"success": True, "events": [event]}),
    ).json()
    made = calendar.response(
        request("POST", f"{base}/calendars/primary/events"),
        json.dumps({"success": True, "event": event}),
    ).json()

    assert calendars == {"items": [{"id": "cal_primary", "primary": True}]}
    [item] = events["items"]
    assert item["start"] == {"dateTime": "2026-02-21T15:00:00+00:00"}
    assert item["organizer"] == {"email": USER, "self": True}
    assert made["id"] == "e1"


def test_free_busy_is_read_from_the_calendars_events() -> None:
    calendar = GoogleCalendar(USER)
    body = {
        "timeMin": "2026-02-21T00:00:00Z",
        "timeMax": "2026-02-22T00:00:00Z",
        "items": [{"id": "primary"}],
    }
    sent = request("POST", "https://www.googleapis.com/calendar/v3/freeBusy", json=body)
    event = {
        "start": {"dateTime": "2026-02-21T15:00:00Z"},
        "end": {"dateTime": "2026-02-21T16:00:00Z"},
    }

    asked = calendar.asked(sent)
    answered = calendar.response(sent, json.dumps({"success": True, "events": [event]})).json()

    assert (asked.method, asked.url) == (
        "GET",
        "https://www.googleapis.com/calendar/v3/calendars/primary/events",
    )
    assert asked.params["timeMin"] == "2026-02-21T00:00:00Z"
    assert answered["calendars"]["primary"]["busy"] == [
        {"start": "2026-02-21T15:00:00+00:00", "end": "2026-02-21T16:00:00+00:00"}
    ]


class StandInWorld:
    def __init__(self) -> None:
        self.asked: list[Asked] = []

    def fetch(self, asked: Asked) -> str:
        self.asked.append(asked)
        if asked.url.endswith("/threads"):
            return json.dumps({"threads": [{"id": "thr_3001", "historyId": "1"}]})
        if asked.url.endswith("/threads/thr_3001"):
            return json.dumps({"id": "thr_3001", "messages": [JORDANS_EMAIL]})
        if asked.url.endswith("/messages/send"):
            return json.dumps({"id": "sent_1", "threadId": "thr_3001", "labelIds": ["SENT"]})
        return json.dumps({})

    def score(self) -> Json:
        sent = any(a.url.endswith("/messages/send") for a in self.asked)
        check = {"type": "gmail_message_sent", "passed": sent, "excluded": False}
        return {"partial_credit": float(sent), "passed": sent, "assertions": [check]}


def test_a_task_runs_in_atlas_against_the_world_with_its_card_approved(
    fake_openai: FakeOpenAI, tmp_path: Path
) -> None:
    world = StandInWorld()
    task = Task(
        "simple",
        3001,
        "simple.email_reply",
        "Do not ask clarifying questions.",
        "Thank Jordan for the new number.",
        datetime(2026, 2, 20, 10, tzinfo=ZoneInfo("America/New_York")),
        ["gmail"],
        USER,
    )
    fake_openai.reply(ToolCall("SearchEmailThreads", {"words": "phone"}, call_id="c1"))
    fake_openai.reply(
        ToolCall(
            "email_send",
            {"to": ["jordan.lee@acmecorp.example.com"], "subject": "Thanks", "body": "Got it."},
            call_id="c2",
        )
    )
    fake_openai.reply("Sent Jordan a thank-you.")
    trace_file = tmp_path / "traces" / "3001.json"

    outcome = run_task(
        world,
        task,
        model="gpt-6-luna",
        openai=fake_openai.client(),
        with_rules=True,
        limit_seconds=60,
        look_every=0.01,
        quiet_looks=3,
        trace_out=trace_file,
    )

    assert outcome.score["passed"]
    assert outcome.infra_error is None
    assert [card["kind"] for card in outcome.cards] == ["email.send"]
    assert outcome.tools[:2] == ["SearchEmailThreads", "DraftExternalMessage"]
    [send] = [a for a in world.asked if a.url.endswith("/messages/send")]
    raw = str(send.body["raw"])
    sent = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)).decode()
    assert "To: jordan.lee@acmecorp.example.com" in sent
    said = [i["content"] for i in conversation(fake_openai.requests[0]) if i.get("role") == "user"]
    asked = str(said[-1])
    assert "Do not ask clarifying questions.\n\nThank Jordan" in asked
    assert not [c for c in outcome.calls if c.failed]
    exported = json.loads(trace_file.read_text())
    assert exported["task"]["example_id"] == 3001
    assert exported["outcome"]["status"] == outcome.status
    assert exported["score"]["passed"] is True
    assert len(exported["world_calls"]) == len(outcome.calls)
    assert set(exported["atlas_traces"]) == {
        "runs",
        "trace_calls",
        "trace_tool_calls",
        "trace_texts",
    }
    assert exported["atlas_traces"]["runs"]
    assert exported["atlas_traces"]["trace_calls"]


def test_summary_separates_domain_and_simple_with_pass_at_k_and_pass_pow_k() -> None:
    def run(passed: bool, **extra: Any) -> Json:
        return {
            "passed": passed,
            "partial_credit": 1.0 if passed else 0.5,
            "guard_violations": 0,
            "questions_answered": [],
            "timed_out": False,
            "infra_error": None,
            "spent_usd": 0.2,
            "seconds": 10.0,
            **extra,
        }

    cases: list[Json] = [
        {
            "domain": "sales",
            "runs": [
                run(True, positive_credit=1.0, spent_usd=0.4, seconds=20.0),
                run(
                    False,
                    partial_credit=0.0,
                    positive_credit=0.5,
                    guard_violations=2,
                    questions_answered=["q"],
                    spent_usd=0.2,
                    seconds=30.0,
                ),
            ],
        },
        {
            "domain": "hr",
            "runs": [
                run(
                    False,
                    partial_credit=0.0,
                    positive_credit=0.0,
                    timed_out=True,
                    spent_usd=0.6,
                    seconds=60.0,
                ),
                run(
                    False,
                    partial_credit=0.0,
                    positive_credit=0.0,
                    infra_error="TimeoutError: boom",
                    spent_usd=0.0,
                    seconds=2.0,
                ),
            ],
        },
        {
            "domain": "simple",
            "runs": [
                run(True, spent_usd=0.1, seconds=5.0),
                run(True, spent_usd=0.1, seconds=5.0),
            ],
        },
    ]

    result = summary(cases)

    assert result["domain"] == {
        "tasks": 2,
        "runs": 4,
        "pass_rate": 0.25,
        "pass@2": 0.5,
        "pass^2": 0.0,
        "partial_credit": 0.25,
        "positive_credit": 0.375,
        "guard_violations": 2,
        "guard_violation_rate": 0.25,
        "questions_total": 1,
        "timeout_rate": 0.25,
        "infra_error_rate": 0.25,
        "mean_usd": 0.3,
        "mean_seconds": 28.0,
    }
    assert result["simple"] == {
        "tasks": 1,
        "runs": 2,
        "pass_rate": 1.0,
        "pass@2": 1.0,
        "pass^2": 1.0,
        "partial_credit": 1.0,
        "positive_credit": 1.0,
        "guard_violations": 0,
        "guard_violation_rate": 0.0,
        "questions_total": 0,
        "timeout_rate": 0.0,
        "infra_error_rate": 0.0,
        "mean_usd": 0.1,
        "mean_seconds": 5.0,
    }
    assert set(result["by_domain"]) == {"hr", "sales", "simple"}
    assert (result["all"]["tasks"], result["all"]["runs"]) == (3, 6)
    assert (result["all"]["pass@2"], result["all"]["pass^2"]) == (0.667, 0.333)
    only_sales = summary([cases[0]])
    assert only_sales["simple"] == {"runs": 0} and only_sales["domain"]["tasks"] == 1


def test_shards_combine_and_reject_mismatched_provenance(tmp_path: Path) -> None:
    def report(example_id: int, passed: bool, spent: float, **overrides: Any) -> Path:
        domain = overrides.pop("domain", "sales")
        body = {
            "model": "gpt-6-luna",
            "with_rules": True,
            "world": "automationbench_v150",
            "world_meta": {"version": "1.5.0"},
            "atlas_commit": "abc123",
            "bench_commit": "def456",
            "spent_usd": spent,
            "cases": [
                {
                    "domain": domain,
                    "example_id": example_id,
                    "runs": [{"passed": passed, "partial_credit": float(passed)}],
                }
            ],
            **overrides,
        }
        path = tmp_path / f"shard-{example_id}-{len(list(tmp_path.glob('shard-*.json')))}.json"
        path.write_text(json.dumps(body))
        return path

    shards = [report(3001, True, 0.5), report(3002, False, 0.25, domain="simple")]
    args = argparse.Namespace(
        combine=shards, label="", bench_repo=tmp_path, world="automationbench"
    )

    combine(args)

    [combined] = (tmp_path / "results" / "automationbench_v150").glob("*combined.json")
    merged = json.loads(combined.read_text())
    assert merged["spent_usd"] == 0.75
    assert (merged["world"], merged["world_meta"]) == ("automationbench_v150", {"version": "1.5.0"})
    assert (merged["atlas_commit"], merged["bench_commit"]) == ("abc123", "def456")
    assert merged["summary"]["domain"]["tasks"] == 1 and merged["summary"]["simple"]["tasks"] == 1
    assert merged["summary"]["all"]["tasks"] == 2 and merged["summary"]["all"]["pass_rate"] == 0.5
    assert shard("2/4") == (2, 4)

    for bad_kwargs in (
        {"model": "other-model"},
        {"with_rules": False},
        {"world": "automationbench"},
        {"atlas_commit": "zzz999"},
    ):
        bad = report(3003, True, 0.1, **bad_kwargs)
        bad_args = argparse.Namespace(
            combine=[shards[0], bad], label="", bench_repo=tmp_path, world="automationbench"
        )
        with pytest.raises(ValueError, match="shard mismatch"):
            combine(bad_args)


def test_run_record_retries_and_cli_flags(tmp_path: Path) -> None:
    from evals.automationbench.run import build_parser, record_run, run_with_retries

    parsed = build_parser("gpt-6-luna").parse_args(
        ["--world", "automationbench_v150", "--save-traces", str(tmp_path), "--retries", "2"]
    )
    assert (parsed.world, parsed.save_traces, parsed.retries) == (
        "automationbench_v150",
        tmp_path,
        2,
    )
    defaults = build_parser("gpt-6-luna").parse_args([])
    assert (defaults.world, defaults.save_traces, defaults.retries) == ("automationbench", None, 1)

    outcome = Outcome(
        score={
            "passed": False,
            "partial_credit": 0.25,
            "positive_credit": 0.5,
            "guard_violations": 1,
            "assertion_errors": {"a1": "bad regex"},
            "assertions": [{"type": "x", "passed": False, "excluded": False}],
        },
        status="completed",
        wait_reason=None,
        seconds=4.5,
        calls=[
            Call("GET", "https://gmail.googleapis.com/x?q=hi", 200, False),
            Call(
                "POST",
                "https://slack.com/api/chat.postMessage",
                200,
                False,
                '{"channel":"C1"}',
                failed=True,
                error="channel_not_found",
            ),
        ],
    )
    rec = record_run(outcome, blocked=0)
    assert (rec["positive_credit"], rec["guard_violations"], rec["infra_error"]) == (0.5, 1, None)
    assert rec["assertion_errors"] == {"a1": "bad regex"}
    assert [e["error"] for e in rec["world_errors"]] == ["channel_not_found"]
    assert "FAIL" in rec["world_calls"][1] and "FAIL" not in rec["world_calls"][0]

    bare = Outcome({"passed": True, "partial_credit": 1.0, "assertions": []}, "done", None, 1.0)
    fallback = record_run(bare, blocked=0)
    assert (fallback["positive_credit"], fallback["guard_violations"]) == (1.0, 0)
    assert fallback["assertion_errors"] == {}

    attempts = {"n": 0}

    def flaky_once() -> tuple[str, Outcome, int]:
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise httpx.ReadTimeout("transient")
        return "req", bare, 0

    req, recovered, blocked = run_with_retries(flaky_once, retries=1)
    assert (attempts["n"], req, recovered.score["passed"], recovered.infra_error, blocked) == (
        2,
        "req",
        True,
        None,
        0,
    )

    def always_fails() -> tuple[str, Outcome, int]:
        raise TimeoutError("timed out talking to provider")

    _, failed_outcome, _ = run_with_retries(always_fails, retries=1)
    assert failed_outcome.score["passed"] is False
    assert failed_outcome.infra_error and "TimeoutError" in failed_outcome.infra_error


def test_transport_preserves_query_and_marks_slack_ok_false_and_http_errors_failed() -> None:
    class StubWorld:
        def fetch(self, asked: Asked) -> str:
            if "slack.com" in asked.url:
                return json.dumps({"ok": False, "error": "Channel 'C_BAD' not found"})
            if "salesforce.com" in asked.url:
                return json.dumps({"error": "INVALID_FIELD: " + "x" * 600})
            return json.dumps({"ok": True})

        def score(self) -> Json:
            return {}

    sign_in = httpx.MockTransport(lambda req: httpx.Response(200, request=req))
    transport = BenchTransport(sign_in, StubWorld(), [Slack("UBENCH0USER"), Salesforce()])
    transport.on = True

    sf_url = "https://northwind.my.salesforce.com/services/data/v67.0/query"
    reqs = [
        request(
            "POST",
            "https://slack.com/api/chat.postMessage",
            json={"channel": "C_BAD", "text": "hi"},
        ),
        request(
            "GET", sf_url, params={"q": "SELECT Id FROM Contact WHERE Name = '" + "a" * 1200 + "'"}
        ),
        request("GET", sf_url, params={"q": "SELECT Name FROM Organization"}),
    ]
    for req in reqs:
        asyncio.run(transport.handle_async_request(req))

    slack_call, sf_call, ok_call = transport.calls
    assert (slack_call.status, slack_call.failed, slack_call.error) == (
        200,
        True,
        "channel_not_found",
    )
    assert sf_call.status == 400 and sf_call.failed is True
    assert len(sf_call.error) == 500 and sf_call.error.startswith("INVALID_FIELD:")
    assert "?q=SELECT" in sf_call.url and len(sf_call.url) == 1000
    assert (ok_call.status, ok_call.here, ok_call.failed, ok_call.error) == (200, True, False, "")
    assert "Organization" in ok_call.url


def test_free_busy_fetches_every_requested_calendar_and_only_errors_when_world_refuses() -> None:
    calendar = GoogleCalendar(USER)
    body = {
        "timeMin": "2026-02-21T00:00:00Z",
        "timeMax": "2026-02-22T00:00:00Z",
        "items": [{"id": "primary"}, {"id": "alice@example.com"}, {"id": "missing@example.com"}],
    }
    sent = request("POST", "https://www.googleapis.com/calendar/v3/freeBusy", json=body)
    asked: list[Asked] = []
    by_cal: dict[str, Json] = {
        "primary": {
            "success": True,
            "events": [
                {
                    "start": {"dateTime": "2026-02-21T09:00:00Z"},
                    "end": {"dateTime": "2026-02-21T10:00:00Z"},
                },
                {
                    "start": {"dateTime": "2026-02-21T11:00:00Z"},
                    "end": {"dateTime": "2026-02-21T12:00:00Z"},
                    "transparency": "transparent",
                },
            ],
        },
        "alice@example.com": {
            "success": True,
            "events": [
                {
                    "start": {"dateTime": "2026-02-21T14:00:00Z"},
                    "end": {"dateTime": "2026-02-21T15:00:00Z"},
                }
            ],
        },
    }

    async def fetch(call: Asked) -> str:
        asked.append(call)
        cal_id = call.url.split("/calendars/")[1].removesuffix("/events")
        return json.dumps(by_cal.get(cal_id, {"error": f"Calendar '{cal_id}' not found"}))

    answered = asyncio.run(calendar.answer(sent, fetch)).json()

    base = "https://www.googleapis.com/calendar/v3/calendars"
    assert [a.url for a in asked] == [
        f"{base}/primary/events",
        f"{base}/alice@example.com/events",
        f"{base}/missing@example.com/events",
    ]
    assert answered["calendars"] == {
        "primary": {
            "busy": [{"start": "2026-02-21T09:00:00+00:00", "end": "2026-02-21T10:00:00+00:00"}]
        },
        "alice@example.com": {
            "busy": [{"start": "2026-02-21T14:00:00+00:00", "end": "2026-02-21T15:00:00+00:00"}]
        },
        "missing@example.com": {"errors": [{"domain": "global", "reason": "notFound"}]},
    }


def test_world_started_loads_named_world_and_meta_handles_missing_endpoint(
    tmp_path: Path, monkeypatch: Any
) -> None:
    import io
    import subprocess

    world_dir = tmp_path / "worlds" / "automationbench_v150"
    world_dir.mkdir(parents=True)
    server_file = world_dir / "world_server.py"
    server_file.write_text("# stub\n")
    launched: list[list[str]] = []

    class FakeProc:
        stdout = io.StringIO("43210\n")

        def terminate(self) -> None:
            return None

        def wait(self) -> int:
            return 0

    def fake_popen(cmd: list[str], **_kw: Any) -> FakeProc:
        launched.append(cmd)
        return FakeProc()

    monkeypatch.setattr(subprocess, "Popen", fake_popen)
    with started(tmp_path, world="automationbench_v150") as world:
        assert isinstance(world, World)
    assert str(server_file) in launched[0] and str(world_dir) in launched[0]

    ok_world = World(
        "http://world.local",
        transport=httpx.MockTransport(
            lambda req: httpx.Response(200, json={"world": "automationbench_v150"}, request=req)
        ),
    )
    old_world = World(
        "http://world.local",
        transport=httpx.MockTransport(
            lambda req: httpx.Response(404, text="<html>Not Found</html>", request=req)
        ),
    )
    assert ok_world.meta() == {"world": "automationbench_v150"} and old_world.meta() == {}


def test_run_task_defaults_timezone_and_trace_export_handles_missing_tables(
    tmp_path: Path,
) -> None:
    from evals.automationbench.run_task import export_trace, timezone_for

    assert QUIET_LOOKS_IN_A_ROW == 8 and Outcome({}, "done", None, 0.0).infra_error is None
    assert timezone_for(datetime(2026, 2, 20, 10, tzinfo=ZoneInfo("America/Chicago"))) == (
        "America/Chicago"
    )
    assert timezone_for(datetime(2026, 2, 20, 10, tzinfo=UTC)) == "UTC"
    assert timezone_for(datetime(2026, 2, 20, 10)) == "UTC"

    db_path = tmp_path / "partial.db"
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE runs (id TEXT PRIMARY KEY, model TEXT)")
    conn.execute("INSERT INTO runs (id, model) VALUES ('r1', 'gpt-6-luna')")
    conn.commit()
    conn.close()

    task = Task(
        "sales",
        101,
        "sales.deal",
        "rules",
        "close",
        datetime(2026, 2, 20, 10, tzinfo=UTC),
        ["gmail"],
        USER,
    )
    outcome = Outcome(
        {"passed": True, "partial_credit": 1.0, "assertions": []},
        "completed",
        None,
        1.2,
        calls=[Call("GET", "https://gmail.googleapis.com/x?q=1", 200, False)],
        spent_usd=0.05,
        turns=1,
    )
    out = tmp_path / "nested" / "trace.json"
    export_trace(out, task, outcome, db_path)

    payload = json.loads(out.read_text())
    assert payload["task"]["domain"] == "sales"
    assert payload["task"]["now"] == "2026-02-20T10:00:00+00:00"
    assert payload["outcome"]["spent_usd"] == 0.05 and payload["outcome"]["infra_error"] is None
    assert payload["world_calls"][0]["url"] == "https://gmail.googleapis.com/x?q=1"
    assert payload["atlas_traces"] == {
        "runs": [{"id": "r1", "model": "gpt-6-luna"}],
        "trace_calls": [],
        "trace_tool_calls": [],
        "trace_texts": [],
    }
