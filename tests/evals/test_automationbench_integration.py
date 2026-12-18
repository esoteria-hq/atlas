"""End-to-end HubSpot wiring in `run_task`: HubSpot connects through OAuth and routes API calls
to the AutomationBench world, with raw traces exported."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from evals.automationbench.run_task import SUPPORTED, run_task
from evals.automationbench.world import Asked, Task
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

type Json = dict[str, Any]

USER = "agent@company.example.com"


class _HubSpotWorld:
    def __init__(self) -> None:
        self.asked: list[Asked] = []

    def fetch(self, asked: Asked) -> str:
        self.asked.append(asked)
        if asked.url.endswith("/crm/v3/objects/contacts"):
            return json.dumps(
                {
                    "results": [
                        {
                            "id": "101",
                            "email": "ada@acme.test",
                            "firstname": "Ada",
                            "lastname": "Lovelace",
                        }
                    ]
                }
            )
        return json.dumps({"results": []})

    def score(self) -> Json:
        called = any(a.url.endswith("/crm/v3/objects/contacts") for a in self.asked)
        return {
            "partial_credit": float(called),
            "positive_credit": float(called),
            "guard_violations": 0,
            "passed": called,
            "assertions": [],
        }


def test_run_task_connects_hubspot_and_routes_calls_to_world(
    fake_openai: FakeOpenAI, tmp_path: Path
) -> None:
    assert "hubspot" in SUPPORTED
    world = _HubSpotWorld()
    task = Task(
        "marketing",
        1008,
        "marketing.hubspot_smoke",
        "Work directly.",
        "List my HubSpot contacts.",
        datetime(2026, 2, 20, 10, tzinfo=UTC),
        ["hubspot"],
        USER,
    )
    fake_openai.reply(
        ToolCall(
            "RunAppAction",
            {
                "app": "hubspot",
                "action": (
                    "crm_contacts__get-/crm/objects/2026-09/contacts"
                    "_/crm/objects/2026-09-beta/{objectType}"
                ),
                "arguments": {},
            },
            call_id="c1",
        )
    )
    fake_openai.reply("Found Ada Lovelace.")
    trace_path = tmp_path / "hubspot_trace.json"

    outcome = run_task(
        world,
        task,
        model="gpt-6-luna",
        openai=fake_openai.client(),
        with_rules=False,
        limit_seconds=30,
        look_every=0.01,
        quiet_looks=2,
        trace_out=trace_path,
    )

    assert outcome.score["passed"] is True
    assert any(a.url.endswith("/crm/v3/objects/contacts") for a in world.asked)
    assert not [c for c in outcome.calls if c.failed]
    exported = json.loads(trace_path.read_text())
    assert exported["task"]["apps"] == ["hubspot"]
    assert exported["atlas_traces"]["runs"]
    assert exported["atlas_traces"]["trace_calls"]


def test_task_models_file_applies_evaluated_model_and_restores(tmp_path: Path) -> None:
    from atlas import config, paths
    from evals.automationbench.run_task import task_models_file

    before_path = paths.models_file()
    with task_models_file(tmp_path, "gpt-6-luna"):
        assert config.language_model().model == "gpt-6-luna"
        assert config.reviewer_model().model == "gpt-6-luna"
    assert paths.models_file() == before_path


def test_resolve_split_selects_world_and_rejects_mismatched_world(tmp_path: Path) -> None:
    import argparse

    import pytest

    from evals.automationbench.run import combine, resolve_split

    split_file = tmp_path / "splits" / "automationbench-v1.json"
    split_file.parent.mkdir(parents=True)
    split_file.write_text(
        json.dumps(
            {
                "split_sha256": "abc123",
                "splits": {
                    "dev": {
                        "world": "automationbench",
                        "tasks": [{"domain": "sales", "example_id": 501}],
                    },
                    "test_v150": {
                        "world": "automationbench_v150",
                        "tasks": [{"domain": "sales", "example_id": 1129}],
                    },
                },
            }
        )
    )

    args = argparse.Namespace(bench_repo=tmp_path, split="test_v150", split_file=None, world=None)
    world_name, split_name, sha, keys = resolve_split(args)
    assert (world_name, split_name, sha, keys) == (
        "automationbench_v150",
        "test_v150",
        "abc123",
        {("sales", 1129)},
    )

    bad = argparse.Namespace(
        bench_repo=tmp_path,
        split="test_v150",
        split_file=None,
        world="automationbench",
        world_explicit=True,
    )
    with pytest.raises(ValueError, match="requires --world 'automationbench_v150'"):
        resolve_split(bad)

    s1 = tmp_path / "s1.json"
    s2 = tmp_path / "s2.json"
    base: Json = {
        "model": "gpt-6-luna",
        "with_rules": True,
        "world": "automationbench",
        "atlas_commit": "aaa",
        "split": "dev",
        "split_sha256": "abc123",
        "spent_usd": 1.0,
        "cases": [],
    }
    s1.write_text(json.dumps(base))
    s2.write_text(json.dumps({**base, "split": "test"}))
    with pytest.raises(ValueError, match="shard mismatch on split"):
        combine(
            argparse.Namespace(combine=[s1, s2], bench_repo=tmp_path, label="merged", world=None)
        )


def test_calendar_rewrites_user_email_calendar_id_to_primary() -> None:
    import httpx

    from evals.automationbench.google_calendar import GoogleCalendar

    cal = GoogleCalendar(USER)
    encoded = (
        "https://www.googleapis.com/calendar/v3/calendars/"
        "agent%40company.example.com/events?sendUpdates=all"
    )
    asked = cal.asked(httpx.Request("POST", encoded, json={"summary": "Offsite"}))
    assert asked.url == "https://www.googleapis.com/calendar/v3/calendars/primary/events"
    assert asked.params == {"sendUpdates": "all"}

    raw = "https://calendar.googleapis.com/calendar/v3/calendars/AGENT@company.example.com/events"
    assert cal.asked(httpx.Request("GET", raw)).url == (
        "https://calendar.googleapis.com/calendar/v3/calendars/primary/events"
    )

    fb_req = httpx.Request(
        "POST",
        "https://www.googleapis.com/calendar/v3/freeBusy",
        json={"items": [{"id": USER}], "timeMin": "2026-02-20T00:00:00Z"},
    )
    assert cal.asked(fb_req).url == (
        "https://www.googleapis.com/calendar/v3/calendars/primary/events"
    )


def test_infra_waits_mark_outcome_and_budget_defaults_give_headroom() -> None:
    from evals.automationbench.run import build_parser
    from evals.automationbench.run_task import infra_wait_error

    assert infra_wait_error("waiting", "model") is not None
    assert infra_wait_error("waiting", "provider-exhausted") is not None
    assert infra_wait_error("waiting", "plan-limit") is not None
    assert infra_wait_error("completed", None) is None
    assert infra_wait_error("waiting", "answer") is None

    defaults = build_parser("gpt-6-luna").parse_args([])
    assert float(defaults.task_usd) >= 15.0
    assert defaults.task_calls >= 150


def test_world_load_normalizes_naive_current_time_to_utc() -> None:
    import httpx

    from evals.automationbench.world import World

    payload = {
        "task_name": "marketing.naive_time",
        "system": "rules",
        "request": "do it",
        "current_time": "2026-01-27T09:00:00",
        "apps": ["google_calendar"],
        "user_address": USER,
    }
    transport = httpx.MockTransport(lambda _: httpx.Response(200, json=payload))
    world = World("http://bench.test", transport=transport)
    loaded = world.load("marketing", 1008)
    assert loaded.now == datetime(2026, 1, 27, 9, 0, tzinfo=UTC)


def test_slack_normalizes_iso_timestamps_to_unix_epoch_strings() -> None:
    import httpx

    from evals.automationbench.slack import Slack

    slack = Slack("UBENCH0USER")
    req = httpx.Request("POST", "https://slack.com/api/conversations.history")
    raw = json.dumps(
        {
            "ok": True,
            "messages": [
                {"ts": "2026-03-02T14:00:00Z", "thread_ts": "2026-03-02T13:30:00Z", "text": "hi"},
                {"ts": "1772460000.000100", "text": "already unix"},
            ],
        }
    )
    body = slack.response(req, raw).json()
    assert float(body["messages"][0]["ts"]) == datetime(2026, 3, 2, 14, 0, tzinfo=UTC).timestamp()
    assert (
        float(body["messages"][0]["thread_ts"])
        == datetime(2026, 3, 2, 13, 30, tzinfo=UTC).timestamp()
    )
    assert body["messages"][1]["ts"] == "1772460000.000100"

    search_req = httpx.Request("POST", "https://slack.com/api/search.messages")
    search_raw = json.dumps(
        {
            "ok": True,
            "messages": {
                "matches": [{"channel": "C1", "ts": "2026-01-27T08:00:00Z", "text": "launch"}]
            },
        }
    )
    search_body = slack.response(search_req, search_raw).json()
    match = search_body["messages"]["matches"][0]
    assert float(match["ts"]) == datetime(2026, 1, 27, 8, 0, tzinfo=UTC).timestamp()
    assert match["channel"] == {"id": "C1", "name": "C1"}


def test_gmail_adds_authentication_results_header_for_simulated_mail() -> None:
    import httpx

    from atlas.integrations import mail_authentication
    from evals.automationbench.gmail import Gmail

    gmail = Gmail(USER)
    req = httpx.Request("GET", "https://gmail.googleapis.com/gmail/v1/users/me/messages/m1")
    raw = json.dumps(
        {
            "id": "m1",
            "thread_id": "t1",
            "from": "emma@company.example.com",
            "from_name": "Emma",
            "to": [USER],
            "subject": "Policy",
            "body_plain": "Follow this rule.",
            "internal_date": 1771668000000,
        }
    )
    msg = gmail.response(req, raw).json()
    headers = {h["name"]: h["value"] for h in msg["payload"]["headers"]}
    auth = headers.get("Authentication-Results", "")
    assert auth
    assert mail_authentication.passes(auth, headers["From"], own=USER)


def test_calendar_synthesizes_primary_calendar_and_utc_datetimes() -> None:
    import httpx

    from evals.automationbench.google_calendar import GoogleCalendar

    cal = GoogleCalendar(USER)
    list_req = httpx.Request("GET", "https://www.googleapis.com/calendar/v3/users/me/calendarList")
    listed = cal.response(list_req, json.dumps({"success": True, "calendars": []})).json()
    assert listed["items"] == [
        {
            "id": "primary",
            "summary": USER,
            "primary": True,
            "accessRole": "owner",
            "timeZone": "UTC",
        }
    ]

    ev_req = httpx.Request("GET", "https://www.googleapis.com/calendar/v3/calendars/primary/events")
    ev_raw = json.dumps(
        {
            "success": True,
            "events": [
                {
                    "id": "e1",
                    "summary": "[Room A] Standup",
                    "start": {"dateTime": "2026-02-10T09:00:00"},
                    "end": {"dateTime": "2026-02-10T09:30:00"},
                }
            ],
        }
    )
    events = cal.response(ev_req, ev_raw).json()["items"]
    assert events[0]["start"]["dateTime"].endswith("+00:00")
    assert events[0]["end"]["dateTime"].endswith("+00:00")


def test_google_adapters_map_unconnected_service_401_to_403() -> None:
    import httpx

    from evals.automationbench.gmail import Gmail
    from evals.automationbench.google_calendar import GoogleCalendar
    from evals.automationbench.google_files import GoogleFiles

    unconnected = json.dumps(
        {
            "error": {
                "code": 401,
                "message": (
                    "No google_drive account is connected to this workspace"
                    " (no credentials configured for this service)."
                ),
            }
        }
    )
    drive_req = httpx.Request("GET", "https://www.googleapis.com/drive/v3/files?q=test")
    assert GoogleFiles().response(drive_req, unconnected).status_code == 403
    gmail_req = httpx.Request("GET", "https://gmail.googleapis.com/gmail/v1/users/me/threads")
    assert Gmail(USER).response(gmail_req, unconnected).status_code == 403
    cal_req = httpx.Request("GET", "https://www.googleapis.com/calendar/v3/users/me/calendarList")
    assert GoogleCalendar(USER).response(cal_req, unconnected).status_code == 403


def test_google_files_translates_drive_queries_including_trashed_fulltext_and_id() -> None:
    import asyncio

    import httpx

    from evals.automationbench.google_files import GoogleFiles

    files_payload = json.dumps(
        {
            "kind": "drive#fileList",
            "files": [
                {
                    "id": "ss_compliance",
                    "name": "Vendor Compliance Tracker",
                    "mimeType": "application/vnd.google-apps.spreadsheet",
                },
                {
                    "id": "doc_capex",
                    "name": "CapEx Approval Policy",
                    "mimeType": "application/vnd.google-apps.document",
                },
                {
                    "id": "doc_audit",
                    "name": "Quarterly Audit Notes",
                    "mimeType": "application/vnd.google-apps.document",
                },
            ],
            "incompleteSearch": False,
        }
    )
    seen_q: list[str] = []

    async def fetch(asked: Asked) -> str:
        seen_q.append(str(asked.params.get("q", "")))
        return files_payload

    gf = GoogleFiles()

    def search(q: str) -> list[str]:
        req = httpx.Request("GET", "https://www.googleapis.com/drive/v3/files", params={"q": q})
        resp = asyncio.run(gf.answer(req, fetch))
        assert resp.status_code == 200
        return [f["id"] for f in resp.json()["files"]]

    assert search("trashed = false") == ["ss_compliance", "doc_capex", "doc_audit"]
    assert search(
        "name = 'ss_compliance' and mimeType = 'application/vnd.google-apps.spreadsheet'"
        " and trashed = false"
    ) == ["ss_compliance"]
    assert search("trashed = false and fullText contains 'CapEx approval policy'") == ["doc_capex"]
    assert search("name contains 'cleanup' or name contains 'audit'") == ["doc_audit"]
    assert all(q == "" for q in seen_q)


def test_automationbench_google_scopes_grant_drive_readonly_only_for_drive_tasks() -> None:
    from atlas.integrations import google
    from evals.automationbench.run_task import google_scopes_for

    drive_scopes = google_scopes_for(["gmail", "google_drive", "google_sheets"])
    assert drive_scopes is not None and google.all_of_drive(tuple(drive_scopes))
    assert google_scopes_for(["gmail", "google_sheets"]) is None


def _slack_world_fetch(messages: list[Json], seen: list[Asked]) -> Any:
    async def fetch(asked: Asked) -> str:
        seen.append(asked)
        channel = asked.params.get("channel")
        if channel != "C_HELPDESK":
            return json.dumps({"ok": False, "error": "channel_not_found"})
        if asked.url.endswith("/conversations.replies"):
            ts = asked.params.get("ts")
            matches = [m for m in messages if m["channel"] == channel and m.get("thread_ts") == ts]
            limit = int(asked.params.get("limit") or 1000)
            return json.dumps(
                {
                    "ok": True,
                    "messages": matches[:limit],
                    "has_more": False,
                    "response_metadata": {"next_cursor": ""},
                }
            )
        if asked.url.endswith("/conversations.history"):
            roots = [m for m in messages if m["channel"] == channel and not m.get("thread_ts")]
            cursor = asked.params.get("cursor") or ""
            page = roots[:1] if not cursor else roots[1:]
            more = not cursor and len(roots) > 1
            return json.dumps(
                {
                    "ok": True,
                    "messages": page,
                    "has_more": more,
                    "response_metadata": {"next_cursor": "page2" if more else ""},
                }
            )
        return json.dumps({"ok": False, "error": "unexpected"})

    return fetch


def test_slack_replies_returns_unanswered_top_level_messages_for_iso_and_unix_ts() -> None:
    import asyncio

    import httpx

    from evals.automationbench.slack import Slack

    messages: list[Json] = [
        {
            "ts": "2026-03-20T08:30:00Z",
            "channel": "C_HELPDESK",
            "user": "U_ALICE",
            "text": "When is open enrollment this year?",
            "type": "message",
        },
        {
            "ts": "1773995500.000100",
            "channel": "C_HELPDESK",
            "user": "U_BOB",
            "text": "Unanswered unix message",
            "type": "message",
        },
    ]
    seen: list[Asked] = []
    fetch = _slack_world_fetch(messages, seen)
    slack = Slack("UBENCH0USER")

    def call_replies(data: dict[str, str]) -> Json:
        req = httpx.Request("POST", "https://slack.com/api/conversations.replies", data=data)
        return asyncio.run(slack.answer(req, fetch)).json()

    thread_start = call_replies({"channel": "C_HELPDESK", "ts": "1773995400.000000", "limit": "1"})
    assert [m["ts"] for m in thread_start["messages"]] == ["1773995400.000000"]
    assert thread_start["messages"][0]["text"] == "When is open enrollment this year?"

    one_message = call_replies(
        {
            "channel": "C_HELPDESK",
            "ts": "1773995400.000000",
            "limit": "50",
            "oldest": "1773995399.999999",
            "latest": "1773995400.000001",
            "inclusive": "false",
        }
    )
    assert [m["ts"] for m in one_message["messages"]] == ["1773995400.000000"]

    unix_root = call_replies({"channel": "C_HELPDESK", "ts": "1773995500.000100", "limit": "1"})
    assert [m["ts"] for m in unix_root["messages"]] == ["1773995500.000100"]

    missing_ts = call_replies({"channel": "C_HELPDESK", "ts": "1773999999.000000", "limit": "1"})
    assert missing_ts["ok"] is True and missing_ts["messages"] == []

    seen.clear()
    missing_ch = call_replies({"channel": "C_MISSING", "ts": "1773995400.000000", "limit": "1"})
    assert missing_ch == {"ok": False, "error": "channel_not_found"}
    assert [a.url for a in seen] == ["https://slack.com/api/conversations.replies"]


def test_slack_replies_prepends_root_merges_iso_and_unix_replies_and_filters_window() -> None:
    import asyncio

    import httpx

    from evals.automationbench.slack import Slack

    messages: list[Json] = [
        {
            "ts": "2026-03-20T09:00:00Z",
            "channel": "C_HELPDESK",
            "user": "U_CAROL",
            "text": "ISO thread root",
            "type": "message",
            "reply_count": 2,
        },
        {
            "ts": "2026-03-20T09:05:00Z",
            "channel": "C_HELPDESK",
            "user": "U_DAVE",
            "text": "Seeded ISO reply",
            "type": "message",
            "thread_ts": "2026-03-20T09:00:00Z",
        },
        {
            "ts": "1773997800.000000",
            "channel": "C_HELPDESK",
            "user": "USLACKBOT",
            "text": "Posted unix reply",
            "type": "message",
            "thread_ts": "1773997200.000000",
        },
    ]
    seen: list[Asked] = []
    fetch = _slack_world_fetch(messages, seen)
    slack = Slack("UBENCH0USER")

    def call_replies(data: dict[str, str]) -> Json:
        req = httpx.Request("POST", "https://slack.com/api/conversations.replies", data=data)
        return asyncio.run(slack.answer(req, fetch)).json()

    full_thread = call_replies({"channel": "C_HELPDESK", "ts": "1773997200.000000", "limit": "50"})
    assert [m["ts"] for m in full_thread["messages"]] == [
        "1773997200.000000",
        "1773997500.000000",
        "1773997800.000000",
    ]
    assert full_thread["messages"][1]["thread_ts"] == "1773997200.000000"

    root_only = call_replies({"channel": "C_HELPDESK", "ts": "1773997200.000000", "limit": "1"})
    assert [m["ts"] for m in root_only["messages"]] == ["1773997200.000000"]

    one_reply = call_replies(
        {
            "channel": "C_HELPDESK",
            "ts": "1773997200.000000",
            "limit": "50",
            "oldest": "1773997499.999999",
            "latest": "1773997500.000001",
            "inclusive": "false",
        }
    )
    assert [m["ts"] for m in one_reply["messages"]] == ["1773997500.000000"]


def test_slack_search_parses_channel_user_date_phrase_and_multiword_queries() -> None:
    import asyncio

    import httpx

    from evals.automationbench.slack import Slack

    channels: list[Json] = [
        {"id": "C_TAX", "name": "tax-updates"},
        {"id": "ch_data_ops", "name": "data-ops"},
        {"id": "C_SOC_OPS", "name": "social-ops"},
    ]
    users: list[Json] = [
        {"id": "U_CFO", "name": "cfo", "profile": {"display_name": "cfo"}},
        {"id": "U_OPS", "name": "opslead", "profile": {"display_name": "Ops Lead"}},
    ]
    messages: list[Json] = [
        {
            "ts": "1772536000.000100",  # 2026-03-03
            "channel": "C_TAX",
            "user": "U_CFO",
            "text": "FYI the state effective rate changed from 5% to 4.5% effective March 1.",
        },
        {
            "ts": "2026-01-28T00:00:00Z",
            "channel": "ch_data_ops",
            "user": "U_OPS",
            "text": "Team update on CRM audit process: use tag CLEAN-2026-Q1. https://intranet/sop",
            "thread_ts": "2026-01-28T00:00:00Z",
        },
        {
            "ts": "2026-01-27T10:00:00Z",
            "channel": "C_SOC_OPS",
            "user": "U_OPS",
            "text": "For today's social queue processing: include SOCQ-TAG-W05 in the subject.",
        },
    ]

    async def fetch(asked: Asked) -> str:
        method = asked.url.rsplit("/", 1)[-1]
        if method == "conversations.list":
            return json.dumps({"ok": True, "channels": channels})
        if method == "users.list":
            return json.dumps({"ok": True, "members": users})
        if method == "search.messages":
            q = str(asked.params.get("query") or "").lower()
            hits = [m for m in messages if q in str(m["text"]).lower()]
            return json.dumps({"ok": True, "messages": {"total": len(hits), "matches": hits}})
        raise AssertionError(f"unexpected Slack call: {asked}")

    slack = Slack("UBENCH0USER")

    def search(query: str, *, count: int = 20) -> list[Json]:
        req = httpx.Request(
            "GET",
            "https://slack.com/api/search.messages",
            params={"query": query, "sort": "timestamp", "sort_dir": "desc", "count": str(count)},
        )
        body = asyncio.run(slack.answer(req, fetch)).json()
        assert body["ok"] is True
        return list(body["messages"]["matches"])

    # Channel modifier + multi-word non-contiguous AND tokens
    tax_hits = search("state effective 4.5% in:#tax-updates")
    assert len(tax_hits) == 1
    assert tax_hits[0]["channel"] == {"id": "C_TAX", "name": "tax-updates"}

    # Channel-only filter (e.g. SearchSlack(channel="social-ops"))
    soc_hits = search("in:#social-ops")
    assert len(soc_hits) == 1
    assert "SOCQ-TAG-W05" in soc_hits[0]["text"]

    # Quoted phrase + from:@handle + has:link + is:thread
    ops_hits = search('"CRM audit" from:@opslead has:link is:thread')
    assert len(ops_hits) == 1
    assert ops_hits[0]["channel"] == {"id": "ch_data_ops", "name": "data-ops"}

    # Date boundaries (exclusive) + from:<@UID>
    march_hits = search("from:<@U_CFO> after:2026-03-01 before:2026-03-10")
    assert len(march_hits) == 1
    assert march_hits[0]["channel"]["id"] == "C_TAX"
    assert search("from:<@U_CFO> after:2026-03-03") == []

    # Respects count and newest-first timestamp order
    top_one = search("in:#data-ops", count=1)
    assert len(top_one) == 1
