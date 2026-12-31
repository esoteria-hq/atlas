"""Figma REST sign-in and bounded design reads through the user's public interfaces."""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas.api.app import create_app
from atlas.integrations.oauth import OAuthApp
from atlas.integrations.providers import Provider, Providers
from atlas.integrations.tokens import read_private
from tests.api.conftest import Waits
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.api.slack_chat import run_tool
from tests.fakes.fake_openai import FakeOpenAI

# Figma's REST docs fix no host; their examples name these.
_ASSET_HOSTS = (
    "figma-alpha-api.s3.us-west-2.amazonaws.com",
    "s3-alpha-sig.figma.com",
    "figma-downloads.s3.amazonaws.com",
)


class Figma:
    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.busy = False
        self.expired = False
        self.refreshed = False
        self.comments: list[dict[str, Any]] = []
        self.denied = False
        self.lost = False
        self.too_large = False
        self.asset_url = (
            "https://figma-alpha-api.s3.us-west-2.amazonaws.com/export.png?signature=private"
        )
        self.user = "9007199254740995"

    def answer(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.path in ("/v1/oauth/token", "/v1/oauth/refresh"):
            self.refreshed = request.url.path.endswith("refresh")
            return httpx.Response(
                200,
                json={
                    "access_token": "fresh" if self.refreshed else "access",
                    "refresh_token": "refresh",
                    "expires_in": 3600,
                },
            )
        if request.url.host in _ASSET_HOSTS:
            return httpx.Response(
                200, content=b"\x89PNG\r\n\x1a\nexport", headers={"Content-Type": "image/png"}
            )
        if request.url.path == "/v1/images/AbC123":
            return httpx.Response(
                200,
                json={"images": {"1:2": self.asset_url}},
            )
        if request.url.path == "/v1/files/AbC123/images":
            return httpx.Response(200, json={"meta": {"images": {"fill-one": self.asset_url}}})
        if request.url.path.endswith("/components") or request.url.path.endswith("/styles"):
            kind = request.url.path.split("/")[-1]
            return httpx.Response(
                200, json={"meta": {kind: [{"key": "published-one", "name": "Checkout"}]}}
            )
        if request.url.path == "/v1/me":
            return httpx.Response(
                200, json={"id": self.user, "email": "priya@acme.com", "handle": "Priya"}
            )
        if self.expired and request.headers["authorization"] == "Bearer access":
            return httpx.Response(401, json={"err": "expired"})
        if request.url.path.endswith("/comments"):
            if request.method == "POST":
                if self.busy:
                    return httpx.Response(429, headers={"Retry-After": "0"}, json={"err": "busy"})
                if self.denied:
                    return httpx.Response(403, json={"err": "permission denied"})
                body = json.loads(request.content)
                value = {
                    "file_key": request.url.path.split("/")[3],
                    "id": str(len(self.comments) + 1),
                    "message": body["message"],
                    "parent_id": body.get("comment_id", ""),
                    "client_meta": body.get("client_meta"),
                    "user": {"id": self.user},
                }
                self.comments.append(value)
                if self.lost:
                    self.lost = False
                    raise httpx.ReadTimeout("lost reply", request=request)
                return httpx.Response(200, json=value)
            key = request.url.path.split("/")[3]
            return httpx.Response(
                200, json={"comments": [item for item in self.comments if item["file_key"] == key]}
            )
        if request.url.path.endswith("/versions"):
            older = "before" in request.url.params
            return httpx.Response(
                200,
                json={
                    "versions": [
                        {"id": "100" if older else "200", "label": "Older" if older else "Latest"}
                    ],
                    "pagination": {}
                    if older
                    else {
                        "next_page": "https://api.figma.com/v1/files/AbC123/versions?before=200&page_size=50"
                    },
                },
            )
        if self.too_large:
            return httpx.Response(200, content=b" " * (10 * 1024 * 1024 + 1))
        return httpx.Response(
            200,
            json={
                "name": "Pilot",
                "nodes": {
                    "1:2": {
                        "document": {
                            "id": "1:2",
                            "type": "FRAME",
                            "name": "Checkout",
                            "fills": [{"type": "IMAGE", "imageRef": "fill-one"}],
                            "children": [{"id": "1:3", "type": "TEXT", "characters": "Buy"}],
                        }
                    }
                },
            },
        )


@pytest.fixture
def figma() -> Figma:
    return Figma()


@pytest.fixture
def client(figma: Figma, fake_openai: FakeOpenAI, waits: Waits) -> Iterator[TestClient]:
    app = OAuthApp(
        "figma",
        "Figma",
        "client",
        "secret",
        "https://www.figma.com/oauth",
        "https://api.figma.com/v1/oauth/token",
        ("current_user:read", "file_content:read", "file_comments:read", "file_comments:write"),
    )

    async def wait(seconds: float) -> None:
        waits.append(seconds)
        if waits.hold:
            await waits.hold.reach()

    http = httpx.AsyncClient(transport=httpx.MockTransport(figma.answer))
    with rep_client(
        create_app(
            openai=fake_openai.client(),
            providers=Providers(Provider(app, http), wait=wait),
            learn_your_voice=False,
        )
    ) as client:
        yield client


def connect(rpc: Rpc, browser: TestClient) -> str:
    url: str = rpc.call("connection.start", {"provider": "figma"})["url"]
    query = parse_qs(urlsplit(url).query)
    assert query["code_challenge_method"] == ["S256"]
    assert (
        browser.get(
            "/oauth/callback", params={"state": query["state"][0], "code": "code"}
        ).status_code
        == 200
    )
    return rpc.call("connection.list")["connections"][-1]["id"]


def test_selected_frame_read_rotates_refused_access_and_explains_authoring_gate(
    rpc: Rpc, browser: TestClient, figma: Figma, fake_openai: FakeOpenAI, isolated_home: Path
) -> None:
    account = connect(rpc, browser)
    assert connect(rpc, browser) == account
    [connection] = rpc.call("connection.list")["connections"]
    assert connection["products"] == ["Figma"]
    assert "Native editing" in connection["notice"]
    figma.expired = True
    result = run_tool(
        fake_openai,
        rpc,
        "ReadFigmaFile",
        {"connection": account, "file": "https://www.figma.com/design/AbC123/pilot?node-id=1-2"},
    )
    assert result["nodes"]["1:2"]["document"]["name"] == "Checkout"
    assert figma.requests[-1].url.path == "/v1/files/AbC123/nodes"
    assert figma.requests[-1].url.params["ids"] == "1:2"
    assert figma.requests[-1].url.params["depth"] == "3"
    assert figma.refreshed
    stored = read_private(isolated_home / "credentials" / f"{account}.json")
    assert (stored["access_token"], stored["refresh_token"]) == ("fresh", "refresh")
    rpc.call("connection.remove", {"connection_id": account})
    assert not (isolated_home / "credentials" / f"{account}.json").exists()


def test_invalid_figma_links_are_not_requested(
    rpc: Rpc, browser: TestClient, figma: Figma, fake_openai: FakeOpenAI
) -> None:
    account = connect(rpc, browser)
    before = len(figma.requests)
    result = run_tool(
        fake_openai,
        rpc,
        "ReadFigmaFile",
        {"connection": account, "file": "https://evil.test/file/secret"},
    )
    assert "error" in result
    assert len(figma.requests) == before


def test_comment_and_reply_keep_exact_file_and_do_not_repeat_uncertain_post(
    rpc: Rpc, browser: TestClient, figma: Figma, fake_openai: FakeOpenAI
) -> None:
    account = connect(rpc, browser)
    args = {
        "connection": account,
        "file": "AbC123",
        "node": "1:2",
        "request_id": "review",
        "message": "Make this clearer",
        "x": 10,
        "y": 20,
    }
    figma.lost = True
    result = run_tool(fake_openai, rpc, "CreateFigmaComment", args)
    assert "error" in result
    assert result["uncertain"] is True
    unconfirmed = next(
        task for task in rpc.call("task.list")["tasks"] if task["wait_reason"] == "reconciliation"
    )
    assert rpc.call("task.continue", {"task_id": unconfirmed["id"]}) == {"accepted": False}
    result = run_tool(fake_openai, rpc, "CreateFigmaComment", args)
    assert "error" in result
    assert len(figma.comments) == 1
    reply = run_tool(
        fake_openai,
        rpc,
        "CreateFigmaComment",
        {
            "connection": account,
            "file": "AbC123",
            "request_id": "reply",
            "message": "Agreed",
            "parent": "1",
        },
    )
    assert reply["comment"]["parent_id"] == "1"
    wrong = run_tool(
        fake_openai,
        rpc,
        "CreateFigmaComment",
        {
            "connection": account,
            "request_id": "wrong",
            "message": "Hello",
            "parent": "1",
            "file": "Other",
        },
    )
    assert "error" in wrong
    assert len(figma.comments) == 2


def test_export_retains_authorized_bytes_without_asset_credentials(
    rpc: Rpc, browser: TestClient, figma: Figma, fake_openai: FakeOpenAI
) -> None:
    import base64

    account = connect(rpc, browser)
    result = run_tool(
        fake_openai,
        rpc,
        "DownloadFigmaNode",
        {"connection": account, "file": "AbC123", "node": "1:2", "format": "png"},
    )
    file = result["file"]
    assert file["name"] == "figma-AbC123-1-2.png"
    assert "private" not in json.dumps(result)
    content = rpc.call("artifact.read", {"id": file["id"]})
    assert base64.b64decode(content["data"]) == b"\x89PNG\r\n\x1a\nexport"
    download = figma.requests[-1]
    assert "authorization" not in download.headers


def test_design_size_is_bounded_and_unknown_asset_destinations_are_refused(
    rpc: Rpc, browser: TestClient, figma: Figma, fake_openai: FakeOpenAI
) -> None:
    account = connect(rpc, browser)
    figma.too_large = True
    result = run_tool(fake_openai, rpc, "ReadFigmaFile", {"connection": account, "file": "AbC123"})
    assert "size limit" in result["error"]
    figma.too_large = False
    figma.asset_url = "https://evil.test/asset.png"
    before = len(figma.requests)
    result = run_tool(
        fake_openai,
        rpc,
        "DownloadFigmaNode",
        {"connection": account, "file": "AbC123", "node": "1:2"},
    )
    assert "unsupported asset destination" in result["error"]
    assert all(request.url.host != "evil.test" for request in figma.requests[before:])


def test_compose_can_read_a_selected_figma_frame(
    rpc: Rpc, browser: TestClient, figma: Figma, fake_openai: FakeOpenAI
) -> None:
    from tests.fakes.fake_openai import ToolCall, conversation

    account = connect(rpc, browser)
    fake_openai.reply(
        ToolCall(
            "ReadFigmaFile",
            {"connection": account, "file": "AbC123", "node": "1:2"},
            call_id="figma-read-1",
        )
    )
    fake_openai.reply("Checkout uses Buy for its button.")
    rpc.call(
        "compose.submit",
        {
            "instruction": "Read this checkout frame and summarize it",
            "screen": {"app": "Browser", "title": "Figma"},
        },
    )
    assert rpc.events_until_complete()[-1]["payload"]["text"] == "Checkout uses Buy for its button."
    [node_read] = [r for r in figma.requests if r.url.path == "/v1/files/AbC123/nodes"]
    assert node_read.url.params["ids"] == "1:2"
    [tool_output] = [
        json.loads(item["output"])
        for body in fake_openai.requests
        for item in conversation(body)
        if item.get("type") == "function_call_output" and item.get("call_id") == "figma-read-1"
    ]
    assert "error" not in tool_output
    assert tool_output["nodes"]["1:2"]["document"]["name"] == "Checkout"


def test_a_compose_press_that_comments_on_figma_ends_saying_it_acted(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    from tests.fakes.fake_openai import ToolCall

    account = connect(rpc, browser)
    comment = {"file": "AbC123", "node": "1:2", "message": "Make this clearer", "x": 10, "y": 20}
    fake_openai.reply(
        ToolCall("CreateFigmaComment", {"connection": account, "request_id": "ask", **comment})
    )
    fake_openai.reply("Your comment is ready for your click.")
    rpc.call(
        "compose.submit",
        {
            "instruction": "Comment on this frame that it should be clearer",
            "screen": {"app": "Browser", "title": "Figma"},
        },
    )

    complete = rpc.events_until_complete()[-1]["payload"]
    assert (complete["text"], complete["acted"]) == ("Your comment is ready for your click.", True)


def test_comment_permission_refusal_can_retry_after_permission_is_restored(
    rpc: Rpc, browser: TestClient, figma: Figma, fake_openai: FakeOpenAI
) -> None:
    account = connect(rpc, browser)
    args = {
        "connection": account,
        "file": "AbC123",
        "node": "1:2",
        "x": 0,
        "y": 0,
        "message": "Review this",
        "request_id": "permission-retry",
    }
    figma.denied = True
    assert "permissions" in run_tool(fake_openai, rpc, "CreateFigmaComment", args)["error"]
    figma.denied = False
    assert "comment" in run_tool(fake_openai, rpc, "CreateFigmaComment", args)
    assert len(figma.comments) == 1


def test_multiple_figma_users_require_an_explicit_connection(
    rpc: Rpc, browser: TestClient, figma: Figma, fake_openai: FakeOpenAI
) -> None:
    first = connect(rpc, browser)
    figma.user = "9007199254740997"
    second = connect(rpc, browser)
    before = len(figma.requests)
    result = run_tool(fake_openai, rpc, "ReadFigmaFile", {"file": "AbC123"})
    assert first in result["error"] and second in result["error"]
    assert len(figma.requests) == before
    assert (
        run_tool(fake_openai, rpc, "ReadFigmaFile", {"connection": first, "file": "AbC123"})[
            "connection"
        ]
        == first
    )


def test_version_history_uses_provider_page_direction_and_rejects_other_destinations(
    rpc: Rpc, browser: TestClient, figma: Figma, fake_openai: FakeOpenAI
) -> None:
    account = connect(rpc, browser)
    args = {"connection": account, "file": "AbC123", "kind": "versions"}
    first = run_tool(fake_openai, rpc, "ListFigmaFileItems", args)
    assert first["more"] is True
    second = run_tool(
        fake_openai, rpc, "ListFigmaFileItems", {**args, "cursor": first["next_cursor"]}
    )
    assert second["versions"][0]["label"] == "Older"
    assert second["more"] is False and second["next_cursor"] is None
    assert figma.requests[-1].url.params["before"] == "200"
    before = len(figma.requests)
    for cursor in (
        "https://evil.test/v1/files/AbC123/versions?before=200",
        "https://api.figma.com/v1/files/Other/versions?before=200",
        "https://api.figma.com/v1/files/AbC123/versions?before=200&unknown=1",
    ):
        result = run_tool(fake_openai, rpc, "ListFigmaFileItems", {**args, "cursor": cursor})
        assert "error" in result
    assert len(figma.requests) == before


@pytest.mark.parametrize("host", _ASSET_HOSTS)
def test_an_image_fill_downloads_from_any_of_figmas_hosts(
    rpc: Rpc, browser: TestClient, figma: Figma, fake_openai: FakeOpenAI, host: str
) -> None:
    import base64

    account = connect(rpc, browser)
    figma.asset_url = f"https://{host}/img/fill-one?Expires=1&Signature=private"
    args = {"connection": account, "file": "AbC123", "node": "1:2", "image_ref": "fill-one"}

    result = run_tool(fake_openai, rpc, "DownloadFigmaNode", args)

    content = rpc.call("artifact.read", {"id": result["file"]["id"]})
    assert base64.b64decode(content["data"]) == b"\x89PNG\r\n\x1a\nexport"
    assert figma.requests[-1].url.host == host
    assert "authorization" not in figma.requests[-1].headers


@pytest.mark.parametrize(
    "url",
    [
        "http://s3-alpha-sig.figma.com/img/fill-one",
        "https://figma-downloads.s3.amazonaws.com.evil.test/img/fill-one",
        "https://figma-someone-else.s3.amazonaws.com/img/fill-one",
        "https://uploads.figma.com/img/fill-one",
        "https://s3-alpha-sig.figma.com:8443/img/fill-one",
    ],
)
def test_an_image_fill_anywhere_else_is_refused_unasked(
    rpc: Rpc, browser: TestClient, figma: Figma, fake_openai: FakeOpenAI, url: str
) -> None:
    account = connect(rpc, browser)
    figma.asset_url = url
    args = {"connection": account, "file": "AbC123", "node": "1:2", "image_ref": "fill-one"}

    result = run_tool(fake_openai, rpc, "DownloadFigmaNode", args)

    assert "unsupported asset destination" in result["error"]
    assert figma.requests[-1].url.host == "api.figma.com"


def test_published_context_and_original_fill_export_keep_selected_node_provenance(
    rpc: Rpc, browser: TestClient, figma: Figma, fake_openai: FakeOpenAI
) -> None:
    account = connect(rpc, browser)
    for kind in ("components", "styles"):
        context = run_tool(
            fake_openai,
            rpc,
            "ListFigmaFileItems",
            {"connection": account, "file": "AbC123", "kind": kind},
        )
        assert context["meta"][kind][0]["key"] == "published-one"
    args = {"connection": account, "file": "AbC123", "node": "1:2", "image_ref": "fill-one"}
    result = run_tool(fake_openai, rpc, "DownloadFigmaNode", args)
    assert result["file"]["name"] == "figma-AbC123-1-2-original.png"
    assert "private" not in json.dumps(result)
    assert "authorization" not in figma.requests[-1].headers
    before = len(figma.requests)
    refused = run_tool(
        fake_openai, rpc, "DownloadFigmaNode", {**args, "image_ref": "outside-selection"}
    )
    assert "wasn't returned for the selected node" in refused["error"]
    assert len(figma.requests) == before + 1


def test_stop_during_figma_comment_wait_prevents_publication(
    rpc: Rpc, browser: TestClient, figma: Figma, fake_openai: FakeOpenAI, waits: Waits
) -> None:
    from tests.fakes.fake_openai import Hold, ToolCall
    from tests.fakes.reviewer import hold_what_reaches_people

    hold_what_reaches_people(fake_openai)
    account = connect(rpc, browser)
    figma.busy = True
    waits.hold = Hold()
    fake_openai.reply(
        ToolCall(
            "CreateFigmaComment",
            {
                "connection": account,
                "file": "AbC123",
                "node": "1:2",
                "x": 0,
                "y": 0,
                "message": "Review this",
                "request_id": "stopped-review",
            },
        )
    )
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply("Ready for your yes.")
    rpc.call("prompt.submit", {"session_id": session, "text": "Post this review comment"})
    from tests.api.test_ws_approvals import card_of, decide, updates_until_settled

    card = card_of(rpc.events_until_complete())
    decide(rpc, card, "approve")
    waits.hold.wait_reached()
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    rpc.call("task.stop", {"task_id": task["id"]})
    waits.hold.release()
    assert updates_until_settled(rpc)[-1]["status"] == "failed"
    assert figma.comments == []


def test_a_comment_card_reads_the_file_and_frame_by_their_names_in_figma(
    rpc: Rpc, browser: TestClient, figma: Figma, fake_openai: FakeOpenAI
) -> None:
    from tests.api.test_ws_approvals import card_of
    from tests.fakes.fake_openai import ToolCall
    from tests.fakes.reviewer import hold_what_reaches_people

    hold_what_reaches_people(fake_openai)

    account = connect(rpc, browser)
    key = "AbC123dEf456GhI789jKl0"
    args = {
        "connection": account,
        "file": f"https://www.figma.com/design/{key}/Pilot",
        "node": "1:2",
        "x": 0,
        "y": 0,
        "message": "Make this clearer",
        "request_id": "named",
    }
    fake_openai.reply(ToolCall("CreateFigmaComment", args))
    fake_openai.reply("Ready for your yes.")
    session = rpc.call("session.create")["session_id"]
    card = card_of(rpc.submit(session, "Prepare this comment for my review before posting"))
    lines = {line["label"]: line["value"] for line in card["body"]["tool_action"]["lines"]}
    assert (lines["File"], lines["Frame"]) == ("Pilot", "Checkout")
    [read] = [r for r in figma.requests if r.url.path == f"/v1/files/{key}/nodes"]
    assert read.url.params["ids"] == "1:2"
    assert figma.comments == []
