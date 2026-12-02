"""Linear account lifecycle and issue access through the rep's sign-in and chat interfaces."""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas.api.app import create_app
from atlas.harness.agent import Clock, utc_now
from atlas.integrations.oauth import OAuthApp
from atlas.integrations.providers import Provider, Providers
from tests.api.conftest import Waits
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.api.slack_chat import run_tool
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_tavily import FakeTavily


class Linear:
    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.organization = "org-one"
        self.member = "rep-one"
        self.retry_after = 0
        self.busy = False
        self.read_busy = False
        self.workspace_label = False
        self.foreign_label = False
        self.error = False
        self.denied = False
        self.lost = False
        self.unconfirmed = False
        self.description = "Ship Friday"
        self.objects: dict[str, dict[str, Any]] = {}
        self.references_fail = False

    def answer(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.path == "/oauth/token":
            return httpx.Response(
                200,
                json={
                    "access_token": "access",
                    "refresh_token": "refresh",
                    "expires_in": 86400,
                    "scope": "read,write",
                },
            )
        if request.url.path == "/oauth/revoke":
            return httpx.Response(200, json={})
        body = json.loads(request.content)
        if "viewer" in body["query"]:
            return httpx.Response(
                200,
                json={
                    "data": {
                        "viewer": {"id": self.member, "email": "priya@acme.com", "name": "Priya"},
                        "organization": {"id": self.organization, "name": "Acme", "urlKey": "acme"},
                    }
                },
            )
        if "AtlasIssueInvolvement" in body["query"]:
            value = self.objects.get(body["variables"]["id"]) or {"assignee": {"id": self.member}}
            return httpx.Response(
                200, json={"data": {"issue": {"id": body["variables"]["id"], **value}}}
            )
        if body["query"].startswith("mutation"):
            if self.busy:
                self.busy = False
                return httpx.Response(
                    400,
                    headers={"Retry-After": str(self.retry_after)},
                    json={"errors": [{"extensions": {"code": "RATELIMITED"}}]},
                )
            return self.change(body, request)
        if "AtlasReference" in body["query"] and self.references_fail:
            return httpx.Response(500, json={"errors": [{"message": "Linear is down"}]})
        if "AtlasReference" in body["query"]:
            resource = body["query"].split("{")[1].strip().split("(")[0]
            identifier = body["variables"]["id"]
            value = self.objects.get(identifier) or {
                "id": identifier,
                "team": {"id": "11111111-1111-4111-8111-111111111111"},
                "name": "Engineering",
                "title": "Pilot",
            }
            if resource == "issueLabel":
                if self.workspace_label:
                    value["team"] = None
                elif self.foreign_label:
                    value["team"] = {"id": "99999999-9999-4999-8999-999999999999"}
            return httpx.Response(200, json={"data": {resource: value}})
        context = self.context(body)
        if context is not None:
            return context
        if self.denied:
            return httpx.Response(403, json={"message": "Issue access denied"})
        if self.read_busy:
            self.read_busy = False
            return httpx.Response(429, json={"errors": [{"extensions": {"code": "RATELIMITED"}}]})
        if self.error:
            return httpx.Response(
                200,
                json={
                    "errors": [{"message": "Not permitted", "extensions": {"code": "FORBIDDEN"}}]
                },
            )
        return httpx.Response(
            200,
            json={
                "data": {
                    "issue": {
                        "id": body["variables"]["id"]
                        if "-4" in body["variables"]["id"]
                        else "issue-one",
                        "team": {"id": "11111111-1111-4111-8111-111111111111"},
                        "identifier": "ENG-42",
                        "title": "Pilot",
                        "description": self.description,
                        "url": "https://linear.app/acme/issue/ENG-42/pilot",
                        "state": {"id": "state-one", "name": "In Progress"},
                    }
                }
            },
        )

    def context(self, body: dict[str, Any]) -> httpx.Response | None:
        if "AtlasList" in body["query"]:
            root = body["query"].split("{")[1].strip().split("(")[0]
            return httpx.Response(
                200,
                json={
                    "data": {
                        root: {
                            "nodes": [
                                {
                                    "id": "issue-one",
                                    "identifier": "ENG-42",
                                    "title": "Pilot",
                                    "name": "Pilot",
                                    "url": "https://linear.app/acme/issue/ENG-42",
                                }
                            ],
                            "pageInfo": {"hasNextPage": True, "endCursor": "next"},
                        }
                    }
                },
            )
        if "AtlasComments" in body["query"]:
            return httpx.Response(
                200,
                json={
                    "data": {
                        "issue": {
                            "id": "issue-one",
                            "url": "https://linear.app/acme/issue/ENG-42",
                            "comments": {
                                "nodes": [
                                    {
                                        "id": "comment-one",
                                        "body": "Customer wants Friday",
                                        "url": "https://linear.app/acme/issue/ENG-42#comment-one",
                                    }
                                ],
                                "pageInfo": {"hasNextPage": False, "endCursor": None},
                            },
                        }
                    }
                },
            )
        if "AtlasProject" in body["query"]:
            return httpx.Response(
                200, json={"data": {"project": self.objects[body["variables"]["id"]]}}
            )
        return None

    def change(self, body: dict[str, Any], request: httpx.Request) -> httpx.Response:
        field = next(
            name
            for name in (
                "issueCreate",
                "issueUpdate",
                "projectCreate",
                "projectUpdate",
                "commentCreate",
            )
            if name in body["query"]
        )
        resource = (
            "comment"
            if field == "commentCreate"
            else ("project" if field.startswith("project") else "issue")
        )
        inputs = body["variables"]["input"]
        identifier = inputs.get("id") or body["variables"].get("id")
        value = {
            "id": identifier,
            "url": "https://linear.app/acme/issue/ENG-43",
            **self.objects.get(identifier, {}),
            **inputs,
        }
        if resource == "issue":
            value["team"] = {"id": inputs.get("teamId", "11111111-1111-4111-8111-111111111111")}
        self.objects[identifier] = value
        if self.lost:
            self.lost = False
            raise httpx.ReadTimeout("lost reply", request=request)
        return httpx.Response(
            200, json={"data": {field: {"success": not self.unconfirmed, resource: value}}}
        )


@pytest.fixture
def linear() -> Linear:
    return Linear()


@pytest.fixture
def client(
    linear: Linear,
    fake_openai: FakeOpenAI,
    waits: Waits,
    fake_tavily: FakeTavily,
    linear_clock: Clock,
    linear_options: dict[str, Any],
) -> Iterator[TestClient]:
    app = OAuthApp(
        "linear",
        "Linear",
        "client",
        "secret",
        "https://linear.app/oauth/authorize",
        "https://api.linear.app/oauth/token",
        ("read", "write"),
    )

    async def wait(seconds: float) -> None:
        waits.append(seconds)
        if waits.hold:
            await waits.hold.reach()

    http = httpx.AsyncClient(transport=httpx.MockTransport(linear.answer))
    with rep_client(
        create_app(
            openai=fake_openai.client(),
            web=fake_tavily.client(utc_now),
            providers=Providers(Provider(app, http), wait=wait),
            learn_your_voice=False,
            clock=linear_clock,
            **linear_options,
        )
    ) as client:
        yield client


def connect(rpc: Rpc, browser: TestClient) -> str:
    url: str = rpc.call("connection.start", {"provider": "linear"})["url"]
    query = parse_qs(urlsplit(url).query)
    assert query["code_challenge_method"] == ["S256"]
    assert query["scope"] == ["read,write"]
    assert query["actor"] == ["user"]
    state = query["state"][0]
    assert (
        browser.get("/oauth/callback", params={"state": state, "code": "code"}).status_code == 200
    )
    return rpc.call("connection.list")["connections"][-1]["id"]


def test_connect_and_read_an_issue(
    rpc: Rpc, browser: TestClient, linear: Linear, fake_openai: FakeOpenAI, isolated_home: Path
) -> None:
    account = connect(rpc, browser)
    [connection] = rpc.call("connection.list")["connections"]
    assert connection["workspace"] == {"id": "org-one", "name": "Acme", "address": "acme"}
    assert connection["products"] == ["Linear"]
    assert connect(rpc, browser) == account
    assert (isolated_home / "credentials" / f"{account}.json").stat().st_mode & 0o777 == 0o600
    result = run_tool(
        fake_openai,
        rpc,
        "ReadLinearIssue",
        {"connection": account, "issue": "https://linear.app/acme/issue/ENG-42"},
    )
    assert result["issue"]["title"] == "Pilot"
    assert result["connection"] == account
    assert json.loads(linear.requests[-1].content)["variables"] == {"id": "ENG-42"}
    linear.organization = "org-two"
    assert connect(rpc, browser) != account
    rpc.call("connection.remove", {"connection_id": account})
    assert not (isolated_home / "credentials" / f"{account}.json").exists()


def test_graphql_errors_are_failures_and_bad_links_never_leave_atlas(
    rpc: Rpc, browser: TestClient, linear: Linear, fake_openai: FakeOpenAI
) -> None:
    account = connect(rpc, browser)
    before = len(linear.requests)
    result = run_tool(
        fake_openai,
        rpc,
        "ReadLinearIssue",
        {"connection": account, "issue": "https://evil.test/ENG-42"},
    )
    assert "error" in result
    assert len(linear.requests) == before
    linear.error = True
    result = run_tool(
        fake_openai, rpc, "ReadLinearIssue", {"connection": account, "issue": "ENG-42"}
    )
    assert "error" in result


def test_a_linear_refusal_says_linears_own_reason(
    rpc: Rpc, browser: TestClient, linear: Linear, fake_openai: FakeOpenAI
) -> None:
    # Live 2026-10-21 "not in this workspace" and a mistyped cursor both read "Linear refused the
    # GraphQL request.", so Atlas couldn't tell the wrong workspace from its own mistake.
    account = connect(rpc, browser)
    linear.error = True

    result = run_tool(
        fake_openai, rpc, "ReadLinearIssue", {"connection": account, "issue": "ENG-42"}
    )

    said = json.dumps(result)
    assert "Not permitted (FORBIDDEN)" in said
    assert "refused the GraphQL request" not in said


def test_find_issues_returns_source_and_bounded_cursor(
    rpc: Rpc, browser: TestClient, linear: Linear, fake_openai: FakeOpenAI
) -> None:
    account = connect(rpc, browser)
    result = run_tool(
        fake_openai,
        rpc,
        "SearchLinear",
        {
            "connection": account,
            "kind": "issues",
            "query": "Pilot",
            "cursor": "earlier",
            "limit": 10,
        },
    )
    assert result["items"][0]["identifier"] == "ENG-42"
    assert result["more"] is True
    assert result["next_cursor"] == "next"
    assert json.loads(linear.requests[-1].content)["variables"] == {
        "first": 10,
        "after": "earlier",
        "filter": {"title": {"containsIgnoreCase": "Pilot"}},
    }


def test_find_takes_a_kind_named_in_the_singular(
    rpc: Rpc, browser: TestClient, linear: Linear, fake_openai: FakeOpenAI
) -> None:
    """A round asked for kind "issue" eight times and every call failed until the loop guard
    paused it; one issue or many, the kind is the same."""
    account = connect(rpc, browser)
    result = run_tool(
        fake_openai, rpc, "SearchLinear", {"connection": account, "kind": "issue", "query": "Pilot"}
    )
    assert result["items"][0]["identifier"] == "ENG-42"
    # Found in the catalog, the call is checked against the schema first, which takes it too.
    through_catalog = run_tool(
        fake_openai,
        rpc,
        "CallDynamicTool",
        {
            "namespace": "linear",
            "toolName": "SearchLinear",
            "arguments": {"connection": account, "kind": "issue", "query": "Pilot"},
        },
    )
    assert through_catalog["items"][0]["identifier"] == "ENG-42"


def test_a_connection_named_as_listed_is_used_and_a_wrong_one_is_refused_saying_how_to_go_on(
    rpc: Rpc, browser: TestClient, linear: Linear, fake_openai: FakeOpenAI
) -> None:
    account = connect(rpc, browser)
    before = len(linear.requests)

    wrong = run_tool(
        fake_openai, rpc, "ReadLinearIssue", {"connection": "linear-2", "issue": "ENG-42"}
    )
    listed = (
        wrong["error"]
        .removeprefix("No Linear connection is linear-2. Connected: ")
        .removesuffix(". Leave connection out to use it.")
    )
    as_listed = run_tool(
        fake_openai, rpc, "ReadLinearIssue", {"connection": listed, "issue": "ENG-42"}
    )

    assert wrong["error"].endswith(f"({account}). Leave connection out to use it.")
    assert len(linear.requests) == before + 1
    assert as_listed["connection"] == account


@pytest.mark.parametrize("outcome", ["lost", "unconfirmed"])
def test_requested_issue_create_update_and_comment_preserve_fields_and_reconcile_lost_reply(
    rpc: Rpc, browser: TestClient, linear: Linear, fake_openai: FakeOpenAI, outcome: str
) -> None:
    account = connect(rpc, browser)
    args = {
        "connection": account,
        "request_id": "follow-up",
        "fields": {"title": "Customer follow-up", "teamId": "11111111-1111-4111-8111-111111111111"},
    }
    linear.lost = outcome == "lost"
    linear.unconfirmed = outcome == "unconfirmed"
    uncertain = run_tool(fake_openai, rpc, "CreateLinearIssue", args)
    assert "error" in uncertain
    assert uncertain["uncertain"] is True
    task = rpc.call("task.list", {"latest": True})["tasks"][0]
    assert (task["status"], task["wait_reason"]) == ("waiting", "reconciliation")
    linear.unconfirmed = False
    recovered = run_tool(fake_openai, rpc, "CreateLinearIssue", args)
    assert recovered["issue"]["title"] == "Customer follow-up"
    identifier = recovered["issue"]["id"]
    mutations = [
        r
        for r in linear.requests
        if r.url.path == "/graphql"
        and json.loads(r.content).get("query", "").startswith("mutation")
    ]
    assert len(mutations) == 1
    updated = run_tool(
        fake_openai,
        rpc,
        "EditLinearIssue",
        {
            "connection": account,
            "request_id": "date",
            "id": identifier,
            "fields": {"dueDate": "2026-10-20"},
        },
    )
    assert updated["issue"]["dueDate"] == "2026-10-20"
    assert json.loads(linear.requests[-1].content)["variables"]["input"] == {
        "dueDate": "2026-10-20"
    }
    comment = run_tool(
        fake_openai,
        rpc,
        "CreateLinearComment",
        {
            "connection": account,
            "request_id": "comment",
            "fields": {"issueId": identifier, "body": "Discuss Friday"},
        },
    )
    assert comment["comment"]["body"] == "Discuss Friday"


def test_create_project_and_update_only_requested_date(
    rpc: Rpc, browser: TestClient, linear: Linear, fake_openai: FakeOpenAI
) -> None:
    account = connect(rpc, browser)
    args = {
        "connection": account,
        "request_id": "rollout",
        "fields": {"name": "Acme rollout", "teamIds": ["11111111-1111-4111-8111-111111111111"]},
    }
    linear.lost = True
    assert "error" in run_tool(fake_openai, rpc, "CreateLinearProject", args)
    result = run_tool(fake_openai, rpc, "CreateLinearProject", args)
    assert len(linear.objects) == 1
    identifier = result["project"]["id"]
    result = run_tool(
        fake_openai,
        rpc,
        "EditLinearProject",
        {
            "connection": account,
            "request_id": "rollout-date",
            "id": identifier,
            "fields": {"targetDate": "2026-11-30"},
        },
    )
    assert result["project"]["targetDate"] == "2026-11-30"
    assert result["project"]["name"] == "Acme rollout"
    assert json.loads(linear.requests[-1].content)["variables"]["input"] == {
        "targetDate": "2026-11-30"
    }
    read = run_tool(
        fake_openai, rpc, "ReadLinearProject", {"connection": account, "id": identifier}
    )
    assert read["project"]["name"] == "Acme rollout"
    assert "AtlasProject" in json.loads(linear.requests[-1].content)["query"]


def test_compose_can_read_linear_in_the_selected_organization(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    from tests.fakes.fake_openai import ToolCall

    account = connect(rpc, browser)
    fake_openai.reply(ToolCall("ReadLinearIssue", {"connection": account, "issue": "ENG-42"}))
    fake_openai.reply("Pilot ships Friday.")
    rpc.call(
        "compose.submit",
        {
            "instruction": "Read ENG-42 and summarize the commitment",
            "screen": {"app": "Browser", "title": "Linear"},
        },
    )
    assert rpc.events_until_complete()[-1]["payload"]["text"] == "Pilot ships Friday."


def test_a_compose_press_that_makes_a_linear_issue_ends_saying_it_acted(
    rpc: Rpc, browser: TestClient, linear: Linear, fake_openai: FakeOpenAI
) -> None:
    from tests.fakes.fake_openai import ToolCall

    account = connect(rpc, browser)
    fields = {"title": "Customer follow-up", "teamId": "11111111-1111-4111-8111-111111111111"}
    fake_openai.reply(
        ToolCall(
            "CreateLinearIssue",
            {"connection": account, "request_id": "follow-up", "fields": fields},
        )
    )
    fake_openai.reply("Logged the follow-up in Linear.")
    rpc.call(
        "compose.submit",
        {
            "instruction": "Log a Linear issue to follow up with the customer",
            "screen": {"app": "Browser", "title": "Linear"},
        },
    )

    complete = rpc.events_until_complete()[-1]["payload"]
    assert (complete["text"], complete["acted"]) == ("Logged the follow-up in Linear.", True)


def test_graphql_quota_refusal_waits_then_makes_one_confirmed_change(
    rpc: Rpc, browser: TestClient, linear: Linear, fake_openai: FakeOpenAI, waits: Waits
) -> None:
    account = connect(rpc, browser)
    linear.busy = True
    result = run_tool(
        fake_openai,
        rpc,
        "CreateLinearIssue",
        {
            "connection": account,
            "request_id": "quota-retry",
            "fields": {"title": "Follow up", "teamId": "11111111-1111-4111-8111-111111111111"},
        },
    )
    assert result["issue"]["title"] == "Follow up"
    assert len(linear.objects) == 1
    assert waits == [0]


def test_workspace_labels_are_allowed_and_other_team_labels_are_refused(
    rpc: Rpc, browser: TestClient, linear: Linear, fake_openai: FakeOpenAI
) -> None:
    account = connect(rpc, browser)
    args = {
        "connection": account,
        "request_id": "workspace-label",
        "id": "22222222-2222-4222-8222-222222222222",
        "fields": {"labelIds": ["33333333-3333-4333-8333-333333333333"]},
    }
    linear.workspace_label = True
    assert "issue" in run_tool(fake_openai, rpc, "EditLinearIssue", args)
    linear.workspace_label = False
    linear.foreign_label = True
    args["request_id"] = "wrong-team-label"
    assert "different team" in run_tool(fake_openai, rpc, "EditLinearIssue", args)["error"]


def test_stop_during_linear_quota_wait_prevents_the_write(
    rpc: Rpc, browser: TestClient, linear: Linear, fake_openai: FakeOpenAI, waits: Waits
) -> None:
    from tests.fakes.fake_openai import Hold, ToolCall

    account = connect(rpc, browser)
    linear.busy = True
    waits.hold = Hold()
    fake_openai.reply(
        ToolCall(
            "CreateLinearIssue",
            {
                "connection": account,
                "request_id": "cancelled-create",
                "fields": {"title": "Follow up", "teamId": "11111111-1111-4111-8111-111111111111"},
            },
        )
    )
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "Create the follow-up issue"})
    waits.hold.wait_reached()
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert rpc.call("task.stop", {"task_id": task["id"]})["accepted"]
    waits.hold.release()
    events = rpc.events_until_complete(session_id=session)
    assert events[-1]["payload"]["status"] == "interrupted"
    assert not any(event["type"] == "approval.request" for event in events)
    [stopped] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert stopped["status"] == "stopped"
    mutations = [
        request
        for request in linear.requests
        if request.url.path == "/graphql"
        and json.loads(request.content).get("query", "").startswith("mutation")
    ]
    assert len(mutations) == 1
    assert linear.objects == {}


def test_definite_quota_refusal_can_retry_after_the_limit_is_released(
    rpc: Rpc, browser: TestClient, linear: Linear, fake_openai: FakeOpenAI
) -> None:
    account = connect(rpc, browser)
    args = {
        "connection": account,
        "request_id": "later-create",
        "fields": {"title": "Follow up", "teamId": "11111111-1111-4111-8111-111111111111"},
    }
    linear.busy, linear.retry_after = True, 300
    assert "error" in run_tool(fake_openai, rpc, "CreateLinearIssue", args)
    assert not linear.objects
    assert "issue" in run_tool(fake_openai, rpc, "CreateLinearIssue", args)
    assert len(linear.objects) == 1


def test_multiple_organizations_require_an_explicit_connection(
    rpc: Rpc, browser: TestClient, linear: Linear, fake_openai: FakeOpenAI
) -> None:
    first = connect(rpc, browser)
    linear.organization = "org-two"
    second = connect(rpc, browser)
    before = len(linear.requests)
    result = run_tool(fake_openai, rpc, "ReadLinearIssue", {"issue": "ENG-42"})
    assert first in result["error"] and second in result["error"]
    assert len(linear.requests) == before
    assert (
        run_tool(fake_openai, rpc, "ReadLinearIssue", {"connection": first, "issue": "ENG-42"})[
            "connection"
        ]
        == first
    )


@pytest.mark.parametrize("kind", ["projects", "teams", "members", "states", "labels"])
def test_reference_searches_and_issue_comments_remain_in_selected_connection(
    rpc: Rpc, browser: TestClient, linear: Linear, fake_openai: FakeOpenAI, kind: str
) -> None:
    account = connect(rpc, browser)
    result = run_tool(
        fake_openai, rpc, "SearchLinear", {"connection": account, "kind": kind, "query": "Pilot"}
    )
    assert result["items"][0]["name"] == "Pilot"
    assert result["connection"] == account and result["next_cursor"] == "next"
    comments = run_tool(
        fake_openai,
        rpc,
        "ListLinearComments",
        {"connection": account, "issue": "ENG-42", "limit": 10},
    )
    assert comments["issue"]["comments"]["nodes"][0]["body"] == "Customer wants Friday"
    assert json.loads(linear.requests[-1].content)["variables"]["first"] == 10


def test_a_call_by_the_project_readers_old_name_still_pages_an_issues_comments(
    rpc: Rpc, browser: TestClient, linear: Linear, fake_openai: FakeOpenAI
) -> None:
    account = connect(rpc, browser)

    comments = run_tool(
        fake_openai,
        rpc,
        "linear_context",
        {"connection": account, "kind": "comments", "id": "ENG-42", "limit": 10},
    )

    assert comments["issue"]["comments"]["nodes"][0]["body"] == "Customer wants Friday"
    assert "comments(first:" in json.loads(linear.requests[-1].content)["query"]


def test_a_linear_issue_needing_approval_waits_for_its_exact_card(
    rpc: Rpc, browser: TestClient, linear: Linear, fake_openai: FakeOpenAI
) -> None:
    from tests.api.test_ws_approvals import card_of, decide, updates_until_settled
    from tests.fakes.fake_openai import ToolCall

    account = connect(rpc, browser)
    rpc.call(
        "permission_levels.set",
        {"connection_id": account, "action": "CreateLinearIssue", "level": "needs_approval"},
    )
    team = "11111111-1111-4111-8111-111111111111"
    linear.objects[team] = {"id": team, "name": "Engineering", "key": "ENG"}
    args = {
        "connection": account,
        "request_id": "review-one",
        "fields": {"title": "Security review", "teamId": team},
    }
    fake_openai.reply(ToolCall("CreateLinearIssue", args))
    fake_openai.reply("Ready for your yes.")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Create the security review issue in Linear")
    assert not any(
        json.loads(r.content).get("query", "").startswith("mutation")
        for r in linear.requests
        if r.url.path != "/oauth/token"
    )
    card = card_of(events)
    assert card["kind"] == "tool.action"
    assert card["yes_word"] == "Allow"
    # Named by the issue it makes, as What Atlas did lists it once it went.
    assert card["summary"] == "Make a Linear issue: Security review"
    assert card["tool_action"]["lines"] == [
        {"label": "Title", "value": "Security review", "before": None},
        {"label": "Team", "value": "Engineering (ENG)", "before": None},
    ]
    decide(rpc, card, "approve")
    created = updates_until_settled(rpc)[-1]
    assert created["status"] == "sent"
    # The card opens the issue it made in Linear.
    assert (created["link"], created["link_app"]) == (
        "https://linear.app/acme/issue/ENG-43",
        "Linear",
    )
    mutations = [
        r
        for r in linear.requests
        if r.url.path != "/oauth/token"
        and json.loads(r.content).get("query", "").startswith("mutation")
    ]
    assert len(mutations) == 1
    # The exact stored call ran: its team by id, never by the name the card read it as.
    assert json.loads(mutations[0].content)["variables"]["input"]["teamId"] == team


def test_a_linear_card_whose_names_cant_be_looked_up_reads_by_the_ids(
    rpc: Rpc, browser: TestClient, linear: Linear, fake_openai: FakeOpenAI
) -> None:
    from tests.api.test_ws_approvals import card_of
    from tests.fakes.fake_openai import ToolCall

    account = connect(rpc, browser)
    rpc.call(
        "permission_levels.set",
        {"connection_id": account, "action": "CreateLinearIssue", "level": "needs_approval"},
    )
    team = "11111111-1111-4111-8111-111111111111"
    linear.references_fail = True
    args = {
        "connection": account,
        "request_id": "review-two",
        "fields": {"title": "Security review", "teamId": team},
    }
    fake_openai.reply(ToolCall("CreateLinearIssue", args))
    fake_openai.reply("Ready for your yes.")
    session = rpc.call("session.create")["session_id"]
    card = card_of(rpc.submit(session, "Create the security review issue"))
    assert {"label": "Team", "value": team, "before": None} in card["tool_action"]["lines"]


def test_a_comment_card_kept_for_the_reps_yes_names_its_issue(
    rpc: Rpc, browser: TestClient, linear: Linear, fake_openai: FakeOpenAI
) -> None:
    from tests.api.test_ws_approvals import card_of
    from tests.fakes.fake_openai import ToolCall
    from tests.fakes.reviewer import hold_what_reaches_people

    # Auto Review holds a comment nobody asked for on its card.
    hold_what_reaches_people(fake_openai)

    account = connect(rpc, browser)
    issue = "22222222-2222-4222-8222-222222222222"
    linear.objects[issue] = {"id": issue, "identifier": "ENG-42", "title": "Pilot"}
    args = {
        "connection": account,
        "request_id": "kickoff",
        "fields": {"issueId": issue, "body": "Kickoff booked with Priya."},
    }
    fake_openai.reply(ToolCall("CreateLinearComment", args))
    # The user asked for it, and the comment keeps its card because it speaks to other people.
    fake_openai.reply("The comment waits for your yes.")
    session = rpc.call("session.create")["session_id"]
    card = card_of(rpc.submit(session, "Note the kickoff on the pilot issue in Linear"))
    lines = card["tool_action"]["lines"]
    assert {"label": "Issue", "value": "ENG-42 · Pilot", "before": None} in lines
