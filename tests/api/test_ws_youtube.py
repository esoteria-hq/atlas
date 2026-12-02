"""YouTube project research stays separate from account sign-in and paid transcripts."""

from collections.abc import Iterator

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas import paths
from atlas.api.app import create_app
from atlas.integrations.providers import Provider, Providers
from atlas.integrations.youtube import youtube_app
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.api.slack_chat import run_tool
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_youtube_research import answer

KEY = "youtube-project-private-test-key"


@pytest.fixture
def youtube_browser(fake_openai: FakeOpenAI) -> Iterator[tuple[TestClient, list[httpx.Request]]]:
    requests: list[httpx.Request] = []

    paths.config_file().parent.mkdir(parents=True, exist_ok=True)
    paths.config_file().write_text(
        "youtube_projects:\n  atlas-test:\n    exclusive_profile: true\n    "
        "retention_policy: atlas_default\n    retention_review: "
        "fixture-contract-only\n    search_day: 1\n    other_day: 10\n    "
        "task_requests: 5\n"
    )
    providers = Providers(
        Provider(
            youtube_app(),
            httpx.AsyncClient(
                transport=httpx.MockTransport(lambda request: answer(request, requests, KEY))
            ),
        )
    )
    with rep_client(
        create_app(
            providers=providers,
            openai=fake_openai.client(),
            learn_your_voice=False,
        )
    ) as browser:
        yield browser, requests


def test_project_key_search_has_a_separate_quota_and_no_google_sign_in(
    youtube_browser: tuple[TestClient, list[httpx.Request]], fake_openai: FakeOpenAI
) -> None:
    browser, requests = youtube_browser
    with browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        added = rpc.call(
            "connection.add_key",
            {"connector": "youtube", "key": KEY, "settings": {"project": "atlas-test"}},
        )
        account = added["connection"]["id"]
        assert "project" in added["connection"]["notice"].lower()
        assert requests == []
        result = run_tool(
            fake_openai,
            rpc,
            "SearchYouTube",
            {"connection": account, "query": "Acme", "kind": "video"},
        )
        assert result["items"][0]["id"] == "Abcdef12345"
        assert result["items"][0]["url"] == "https://www.youtube.com/watch?v=Abcdef12345"
        assert result["items"][0]["published_at"] == "2026-10-01T12:00:00Z"
        assert result["quota"]["bucket"] == "search"
        assert result["quota"]["reserved_units"] == 1
        assert result["next_cursor"]
        assert result["untrusted"]
        from tests.fakes.fake_openai import ToolCall

        fake_openai.reply(ToolCall("SearchYouTube", {"connection": account, "query": "Acme"}))
        session = rpc.call("session.create")["session_id"]
        rpc.submit(session, "Search YouTube again")
        task = rpc.call("task.list", {"session_id": session})["tasks"][0]
        assert (task["status"], task["wait_reason"]) == ("waiting", "quota")
        assert len(requests) == 1
        assert {c["provider"] for c in rpc.call("connection.list")["connections"]} == {"youtube"}


def test_youtube_details_preserve_upload_playlist_and_separate_metadata_quota(
    youtube_browser: tuple[TestClient, list[httpx.Request]], fake_openai: FakeOpenAI
) -> None:
    browser, requests = youtube_browser
    with browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        account = rpc.call(
            "connection.add_key",
            {"connector": "youtube", "key": KEY, "settings": {"project": "atlas-test"}},
        )["connection"]["id"]
        channel = run_tool(
            fake_openai,
            rpc,
            "ReadYouTubeItem",
            {"connection": account, "kind": "channel", "id": "UC" + "a" * 22},
        )
        assert channel["item"]["uploads_playlist_id"] == "UU" + "a" * 22
        assert channel["item"]["statistics"]["subscriberCount"] == "100"
        assert channel["quota"]["bucket"] == "other"
        video = run_tool(
            fake_openai,
            rpc,
            "ReadYouTubeItem",
            {"connection": account, "kind": "video", "id": "Abcdef12345"},
        )
        assert video["item"]["duration"] == "PT5M"
        assert video["quota"]["used_units"] == 2
        assert video["availability"] == "available"
        wrong = run_tool(
            fake_openai,
            rpc,
            "ReadYouTubeItem",
            {"connection": account, "kind": "video", "id": "WrongID1234"},
        )
        assert "identity" in wrong["error"]
        assert len(requests) == 3


def test_upload_playlist_page_keeps_entry_and_video_dates_and_binds_cursor(
    youtube_browser: tuple[TestClient, list[httpx.Request]], fake_openai: FakeOpenAI
) -> None:
    browser, requests = youtube_browser
    with browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        account = rpc.call(
            "connection.add_key",
            {"connector": "youtube", "key": KEY, "settings": {"project": "atlas-test"}},
        )["connection"]["id"]
        args = {"connection": account, "playlist_id": "UU" + "a" * 22}
        result = run_tool(fake_openai, rpc, "ListYouTubePlaylistVideos", args)
        assert result["items"][0]["entry_id"] == "playlist-entry-1"
        assert result["items"][0]["id"] == "Abcdef12345"
        assert result["items"][0]["published_at"] == "2026-10-01T12:00:00Z"
        assert result["items"][0]["added_at"] == "2026-10-02T12:00:00Z"
        wrong = run_tool(
            fake_openai,
            rpc,
            "ListYouTubePlaylistVideos",
            {**args, "playlist_id": "PL" + "b" * 22, "cursor": result["next_cursor"]},
        )
        assert "cursor" in wrong["error"]
        assert len(requests) == 1


def test_youtube_public_comment_thread_and_replies_preserve_dates_and_parentage(
    youtube_browser: tuple[TestClient, list[httpx.Request]], fake_openai: FakeOpenAI
) -> None:
    browser, requests = youtube_browser
    with browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        account = rpc.call(
            "connection.add_key",
            {"connector": "youtube", "key": KEY, "settings": {"project": "atlas-test"}},
        )["connection"]["id"]
        args = {"connection": account, "video_id": "Abcdef12345"}
        page = run_tool(fake_openai, rpc, "ListYouTubeComments", args)
        comment = page["comments"][0]
        assert comment["id"] == "UgComment1"
        assert comment["thread_id"] == "thread-1"
        assert comment["text"] == "Great launch"
        assert comment["updated_at"] == "2026-10-02T13:00:00Z"
        assert comment["reply_count"] == 2
        assert page["availability"] == "available"
        reply = run_tool(
            fake_openai, rpc, "ListYouTubeComments", {**args, "parent_id": "UgComment1"}
        )
        assert reply["comments"][0]["parent_id"] == "UgComment1"
        assert reply["comments"][0]["published_at"] == "2026-10-02T14:00:00Z"
        assert len(requests) == 2


def test_disabled_youtube_comments_stay_explicit_and_do_not_expose_provider_error_body(
    youtube_browser: tuple[TestClient, list[httpx.Request]], fake_openai: FakeOpenAI
) -> None:
    browser, requests = youtube_browser
    with browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        account = rpc.call(
            "connection.add_key",
            {"connector": "youtube", "key": KEY, "settings": {"project": "atlas-test"}},
        )["connection"]["id"]
        result = run_tool(
            fake_openai,
            rpc,
            "ListYouTubeComments",
            {"connection": account, "video_id": "Disabled123"},
        )
        assert result["availability"] == "disabled"
        assert result["comments"] == []
        assert "disabled" in result["coverage"]
        assert result["quota"]["reserved_units"] == 1
        assert KEY not in str(result)
        assert len(requests) == 1


def test_invalid_youtube_key_requires_reconnect_without_leaking_the_key(
    youtube_browser: tuple[TestClient, list[httpx.Request]], fake_openai: FakeOpenAI
) -> None:
    browser, requests = youtube_browser
    with browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        account = rpc.call(
            "connection.add_key",
            {
                "connector": "youtube",
                "key": "invalid-project-key",
                "settings": {"project": "atlas-test"},
            },
        )["connection"]["id"]
        result = run_tool(
            fake_openai, rpc, "SearchYouTube", {"connection": account, "query": "Acme"}
        )
        assert "Reconnect" in result["error"]
        assert "invalid-project-key" not in str(result)
        assert rpc.call("connection.list")["connections"][0]["state"] == "needs_reconnect"
        assert len(requests) == 1


def test_quota_refusal_is_not_reported_as_disabled_comments(
    youtube_browser: tuple[TestClient, list[httpx.Request]], fake_openai: FakeOpenAI
) -> None:
    browser, requests = youtube_browser
    with browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        account = rpc.call(
            "connection.add_key",
            {"connector": "youtube", "key": KEY, "settings": {"project": "atlas-test"}},
        )["connection"]["id"]
        result = run_tool(
            fake_openai,
            rpc,
            "ListYouTubeComments",
            {"connection": account, "video_id": "QuotaFail12"},
        )
        assert "quota" in result.get("error", "").lower()
        assert result.get("availability") != "disabled"
        assert len(requests) == 1


def test_operator_project_assignment_cannot_be_changed_by_editing_connection_settings(
    youtube_browser: tuple[TestClient, list[httpx.Request]], fake_openai: FakeOpenAI
) -> None:
    from tests.api.rpc import RpcError

    browser, requests = youtube_browser
    with browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        account = rpc.call(
            "connection.add_key",
            {"connector": "youtube", "key": KEY, "settings": {"project": "atlas-test"}},
        )["connection"]["id"]
        with pytest.raises(RpcError, match="project"):
            rpc.call(
                "connection.update",
                {"connection_id": account, "settings": {"project": "other-project"}},
            )
        result = run_tool(
            fake_openai, rpc, "SearchYouTube", {"connection": account, "query": "Acme"}
        )
        assert result["quota"]["project"] == "atlas-test"
        assert len(requests) == 1


def test_same_youtube_key_cannot_reconnect_under_a_different_quota_project(
    youtube_browser: tuple[TestClient, list[httpx.Request]],
) -> None:
    browser, requests = youtube_browser
    with browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        first = rpc.call(
            "connection.add_key",
            {"connector": "youtube", "key": KEY, "settings": {"project": "atlas-project"}},
        )
        assert first["refused"] is None
        rpc.call("connection.remove", {"connection_id": first["connection"]["id"]})
        second = rpc.call(
            "connection.add_key",
            {"connector": "youtube", "key": KEY, "settings": {"project": "another-project"}},
        )
        assert "already bound" in second["refused"]
        assert requests == []


def test_search_with_nothing_connected_says_so_without_an_empty_list(
    youtube_browser: tuple[TestClient, list[httpx.Request]], fake_openai: FakeOpenAI
) -> None:
    browser, requests = youtube_browser
    with browser.websocket_connect("/ws") as socket:
        result = run_tool(fake_openai, Rpc(socket), "SearchYouTube", {"query": "Acme"})
    assert result["error"] == (
        "YouTube Data API isn't connected. Ask the user to connect it on the Connectors page."
    )
    assert requests == []


def test_search_naming_an_unknown_connection_lists_the_connected_ones(
    youtube_browser: tuple[TestClient, list[httpx.Request]], fake_openai: FakeOpenAI
) -> None:
    browser, requests = youtube_browser
    with browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        added = rpc.call(
            "connection.add_key",
            {"connector": "youtube", "key": KEY, "settings": {"project": "atlas-test"}},
        )["connection"]
        result = run_tool(
            fake_openai, rpc, "SearchYouTube", {"connection": "not-a-connection", "query": "Acme"}
        )
    assert result["error"].startswith(
        "No YouTube Data API connection is not-a-connection. Connected: "
    )
    assert result["error"].endswith(f"({added['id']}). Leave connection out to use it.")
    assert requests == []
