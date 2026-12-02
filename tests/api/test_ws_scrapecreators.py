"""A rep-funded public source connection, requested reads and separate provider-unit costs."""

import json
from collections.abc import Iterator

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas import paths
from atlas.api.app import create_app
from atlas.integrations.cloud_computer_config import save_cloud_computer
from atlas.integrations.providers import Provider, Providers
from atlas.integrations.scrapecreators import scrapecreators_app
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.api.slack_chat import run_tool
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation
from tests.fakes.fake_scrapecreators_research import answer
from tests.waits import HANG_GUARD

KEY = "scrapecreators-private-key-for-test"


@pytest.fixture
def research_wait() -> Hold:
    return Hold()


@pytest.fixture
def scrape_browser(
    fake_openai: FakeOpenAI, fake_cloud_computer: FakeCloudComputer, research_wait: Hold
) -> Iterator[tuple[TestClient, list[httpx.Request]]]:
    requests: list[httpx.Request] = []

    paths.config_file().parent.mkdir(parents=True, exist_ok=True)
    paths.config_file().write_text(
        "cloud_computer: http://computer:8790\nresearch_rates:\n  "
        "scrapecreators:\n    dated: '2026-10-11'\n    usd_per_unit: 0.01\n    "
        "profile_day_units: 100\n    task_units: 20\n    exclusive_profile: "
        "true\n    retention_policy: atlas_default\n    retention_review: "
        "fixture-contract-only\n    operations:\n      tiktok_profile: 1\n      "
        "tiktok_videos: 1\n      tiktok_search: 1\n      tiktok_read: 1\n      "
        "tiktok_transcript: 1\n      tiktok_comments: 1\n      tiktok_replies: "
        "1\n      linkedin_profile: 1\n      linkedin_company: 1\n      "
        "linkedin_posts: 1\n      youtube_transcript: 1\n"
    )
    save_cloud_computer("http://computer:8790", "test-only-computer-key")

    async def wait(_: float) -> None:
        await research_wait.reach()

    providers = Providers(
        Provider(
            scrapecreators_app(),
            httpx.AsyncClient(
                transport=httpx.MockTransport(lambda request: answer(request, requests, KEY))
            ),
        ),
        wait=wait,
    )
    with rep_client(
        create_app(
            providers=providers,
            cloud_computer=fake_cloud_computer.client(),
            openai=fake_openai.client(),
            learn_your_voice=False,
        )
    ) as browser:
        yield browser, requests


def test_connect_does_not_spend_and_first_requested_profile_records_credits(
    scrape_browser: tuple[TestClient, list[httpx.Request]], fake_openai: FakeOpenAI
) -> None:
    browser, requests = scrape_browser
    with browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        added = rpc.call(
            "connection.add_key",
            {
                "connector": "scrapecreators",
                "key": KEY,
                "settings": {},
            },
        )
        connection = added["connection"]
        assert added["refused"] is None
        assert "unverified" in connection["notice"].lower()
        assert requests == []
        result = run_tool(
            fake_openai,
            rpc,
            "ReadTikTokProfile",
            {
                "connection": connection["id"],
                "handle": "acme",
            },
        )
        assert result["profile"]["id"] == "123456"
        assert result["profile"]["url"] == "https://www.tiktok.com/@acme"
        assert result["usage"]["provider_units"] == 1
        assert result["usage"]["estimated_usd"] == 0.01
        assert KEY not in str(result)
        assert len(requests) == 1
        costs = rpc.call("cost.read")
        assert costs["paid_tools_estimated_usd"] == 0.01
        assert costs["research_usage"][0]["provider_units"] == 1
        refreshed = rpc.call("connection.list")["connections"][0]
        assert refreshed["notice"] is None
        rpc.call("connection.remove", {"connection_id": connection["id"]})
        refused = run_tool(
            fake_openai,
            rpc,
            "ReadTikTokProfile",
            {
                "connection": connection["id"],
                "handle": "acme",
            },
        )
        assert "error" in refused
        assert len(requests) == 1


def test_uncertain_read_retains_credit_reservation_and_wrong_key_requires_reconnect(
    scrape_browser: tuple[TestClient, list[httpx.Request]], fake_openai: FakeOpenAI
) -> None:
    browser, requests = scrape_browser
    with browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        account = rpc.call(
            "connection.add_key", {"connector": "scrapecreators", "key": KEY, "settings": {}}
        )["connection"]["id"]
        result = run_tool(
            fake_openai, rpc, "ReadTikTokProfile", {"connection": account, "handle": "timeout"}
        )
        assert "error" in result
        assert KEY not in str(result)
        costs = rpc.call("cost.read")
        assert costs["research_usage"][0]["reserved_units"] == 1
        assert costs["reserved_or_uncertain_usd"] >= 0.01
        refused = run_tool(
            fake_openai, rpc, "ReadTikTokProfile", {"connection": account, "handle": "denied"}
        )
        assert "Reconnect" in refused["error"]
        assert KEY not in str(refused)
        assert rpc.call("connection.list")["connections"][0]["state"] == "needs_reconnect"
        assert len(requests) == 2


def test_unit_limit_stops_second_read_before_dispatch(
    scrape_browser: tuple[TestClient, list[httpx.Request]], fake_openai: FakeOpenAI
) -> None:
    from tests.fakes.fake_openai import ToolCall

    browser, requests = scrape_browser
    paths.config_file().write_text(
        paths.config_file().read_text().replace("task_units: 20", "task_units: 1")
    )
    with browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        account = rpc.call(
            "connection.add_key", {"connector": "scrapecreators", "key": KEY, "settings": {}}
        )["connection"]["id"]
        fake_openai.reply(ToolCall("ReadTikTokProfile", {"connection": account, "handle": "acme"}))
        fake_openai.reply(ToolCall("ReadTikTokProfile", {"connection": account, "handle": "acme"}))
        session = rpc.call("session.create")["session_id"]
        rpc.submit(session, "Research this public TikTok profile twice")
        task = rpc.call("task.list", {"session_id": session})["tasks"][0]
        assert (task["status"], task["wait_reason"]) == ("waiting", "quota")
        assert len(requests) == 1


def test_profile_video_pages_keep_source_identity_and_bind_cursor_to_connection_and_query(
    scrape_browser: tuple[TestClient, list[httpx.Request]], fake_openai: FakeOpenAI
) -> None:
    browser, requests = scrape_browser
    with browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        account = rpc.call(
            "connection.add_key", {"connector": "scrapecreators", "key": KEY, "settings": {}}
        )["connection"]["id"]
        first = run_tool(
            fake_openai,
            rpc,
            "ListTikTokVideos",
            {"connection": account, "handle": "acme", "limit": 1},
        )
        assert first["videos"][0]["url"] == "https://www.tiktok.com/@acme/video/7890"
        assert [video["id"] for video in first["videos"]] == ["7890", "7891", "7892"]
        assert first["videos"][0]["published_at"] == 1770000000
        assert "download_addr" not in str(first)
        cursor = first["next_cursor"]
        assert cursor
        wrong = run_tool(
            fake_openai,
            rpc,
            "ListTikTokVideos",
            {"connection": account, "handle": "other", "limit": 1, "cursor": cursor},
        )
        assert "cursor" in wrong["error"].lower()
        last = run_tool(
            fake_openai,
            rpc,
            "ListTikTokVideos",
            {"connection": account, "handle": "acme", "limit": 1, "cursor": cursor},
        )
        assert last["next_cursor"] is None
        assert len(requests) == 2
        assert rpc.call("cost.read")["research_usage"][0]["provider_units"] == 2


def test_tiktok_search_keeps_filters_and_public_video_links(
    scrape_browser: tuple[TestClient, list[httpx.Request]], fake_openai: FakeOpenAI
) -> None:
    browser, requests = scrape_browser
    with browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        account = rpc.call(
            "connection.add_key", {"connector": "scrapecreators", "key": KEY, "settings": {}}
        )["connection"]["id"]
        found = run_tool(
            fake_openai,
            rpc,
            "SearchTikTok",
            {
                "connection": account,
                "query": "launch",
                "date_posted": "this-week",
                "sort_by": "date-posted",
                "limit": 1,
            },
        )
        assert [video["id"] for video in found["videos"]] == ["7890", "7891", "7892"]
        assert found["videos"][0]["url"] == "https://www.tiktok.com/@acme/video/7890"
        assert found["next_cursor"]
        bad = run_tool(
            fake_openai,
            rpc,
            "SearchTikTok",
            {"connection": account, "query": "launch", "date_posted": "forever"},
        )
        assert "date_posted" in bad["error"]
        assert len(requests) == 1


def test_named_tiktok_video_read_never_downloads_media(
    scrape_browser: tuple[TestClient, list[httpx.Request]], fake_openai: FakeOpenAI
) -> None:
    browser, requests = scrape_browser
    with browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        account = rpc.call(
            "connection.add_key", {"connector": "scrapecreators", "key": KEY, "settings": {}}
        )["connection"]["id"]
        result = run_tool(
            fake_openai,
            rpc,
            "ReadTikTokVideo",
            {"connection": account, "handle": "acme", "id": "7890"},
        )
        assert result["video"]["text"] == "A launch"
        assert result["video"]["url"] == "https://www.tiktok.com/@acme/video/7890"
        assert "play_addr" not in str(result)
        invalid = run_tool(
            fake_openai,
            rpc,
            "ReadTikTokVideo",
            {"connection": account, "handle": "acme", "id": "https://127.0.0.1/private"},
        )
        assert "numeric" in invalid["error"]
        assert len(requests) == 1


def test_tiktok_transcript_keeps_timing_and_missing_text_is_not_video_metadata(
    scrape_browser: tuple[TestClient, list[httpx.Request]], fake_openai: FakeOpenAI
) -> None:
    browser, requests = scrape_browser
    with browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        account = rpc.call(
            "connection.add_key", {"connector": "scrapecreators", "key": KEY, "settings": {}}
        )["connection"]["id"]
        args = {"connection": account, "handle": "acme", "id": "7890", "language": "en"}
        result = run_tool(fake_openai, rpc, "ReadTikTokTranscript", args)
        assert result["availability"] == "available"
        assert "00:00:01.000 --> 00:00:02.000" in result["transcript"]
        assert result["text_type"] == "webvtt"
        assert result["requested_language"] == "en"
        assert result["url"] == "https://www.tiktok.com/@acme/video/7890"
        missing = run_tool(fake_openai, rpc, "ReadTikTokTranscript", {**args, "id": "7891"})
        assert missing["availability"] == "missing"
        assert missing["transcript"] is None
        assert len(requests) == 2


def test_tiktok_comments_and_replies_preserve_threading_without_a_media_fetch(
    scrape_browser: tuple[TestClient, list[httpx.Request]], fake_openai: FakeOpenAI
) -> None:
    browser, requests = scrape_browser
    with browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        account = rpc.call(
            "connection.add_key", {"connector": "scrapecreators", "key": KEY, "settings": {}}
        )["connection"]["id"]
        args = {"connection": account, "handle": "acme", "id": "7890", "limit": 1}
        result = run_tool(fake_openai, rpc, "ListTikTokComments", args)
        assert [comment["id"] for comment in result["comments"]] == ["5678", "5688", "5698"]
        assert result["comments"][0]["text"] == "A comment"
        assert result["next_cursor"] is None
        reply = run_tool(fake_openai, rpc, "ListTikTokComments", {**args, "comment_id": "5678"})
        assert reply["comments"][0]["parent_comment"] == "5678"
        assert reply["comments"][0]["video_id"] == "7890"
        assert len(requests) == 2


def test_scrapecreators_product_settings_are_visible_and_denied_reads_cannot_dispatch(
    scrape_browser: tuple[TestClient, list[httpx.Request]], fake_openai: FakeOpenAI
) -> None:
    browser, requests = scrape_browser
    with browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        connection = rpc.call(
            "connection.add_key", {"connector": "scrapecreators", "key": KEY, "settings": {}}
        )["connection"]
        assert connection["products"] == ["TikTok"]
        changed = rpc.call(
            "connection.update", {"connection_id": connection["id"], "settings": {"tiktok": "no"}}
        )["connection"]
        assert changed["products"] == []
        refused = run_tool(
            fake_openai,
            rpc,
            "ReadTikTokProfile",
            {"connection": connection["id"], "handle": "acme"},
        )
        assert "error" in refused
        assert requests == []


def test_public_linkedin_profile_requires_product_permission_and_discloses_missing_career_fields(
    scrape_browser: tuple[TestClient, list[httpx.Request]], fake_openai: FakeOpenAI
) -> None:
    browser, requests = scrape_browser
    with browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        account = rpc.call(
            "connection.add_key", {"connector": "scrapecreators", "key": KEY, "settings": {}}
        )["connection"]["id"]
        args = {"connection": account, "slug": "acme-rep"}
        denied = run_tool(fake_openai, rpc, "ReadLinkedInProfile", args)
        assert "error" in denied
        assert requests == []
        rpc.call("connection.update", {"connection_id": account, "settings": {"linkedin": "yes"}})
        result = run_tool(fake_openai, rpc, "ReadLinkedInProfile", args)
        assert result["profile"]["name"] == "Acme Rep"
        assert result["profile"]["url"] == "https://www.linkedin.com/in/acme-rep/"
        assert result["unavailable_fields"] == ["job_title", "work_history"]
        assert "experience" not in str(result)
        assert "image" not in str(result)
        assert result["posts"][0]["id"] == "7890"
        assert len(requests) == 1


def test_public_linkedin_company_retains_provider_identity_and_public_location(
    scrape_browser: tuple[TestClient, list[httpx.Request]], fake_openai: FakeOpenAI
) -> None:
    browser, requests = scrape_browser
    with browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        account = rpc.call(
            "connection.add_key",
            {"connector": "scrapecreators", "key": KEY, "settings": {"linkedin": "yes"}},
        )["connection"]["id"]
        result = run_tool(
            fake_openai, rpc, "ReadLinkedInCompany", {"connection": account, "slug": "acme"}
        )
        assert result["company"]["id"] == "654321"
        assert result["company"]["url"] == "https://www.linkedin.com/company/acme/"
        assert result["company"]["location"] == {"city": "London"}
        assert len(requests) == 1


def test_linkedin_company_posts_have_source_dates_and_explicit_charged_pagination(
    scrape_browser: tuple[TestClient, list[httpx.Request]], fake_openai: FakeOpenAI
) -> None:
    browser, requests = scrape_browser
    with browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        account = rpc.call(
            "connection.add_key",
            {"connector": "scrapecreators", "key": KEY, "settings": {"linkedin": "yes"}},
        )["connection"]["id"]
        args = {"connection": account, "slug": "acme", "limit": 2}
        result = run_tool(fake_openai, rpc, "ListLinkedInCompanyPosts", args)
        assert [post["id"] for post in result["posts"]] == ["7890", "7891", "7892"]
        assert result["posts"][0]["published_at"] == "2026-10-10T12:00:00Z"
        assert result["posts"][0]["id"] == "7890"
        assert result["next_cursor"]
        denied = run_tool(
            fake_openai,
            rpc,
            "ListLinkedInCompanyPosts",
            {**args, "slug": "other", "cursor": result["next_cursor"]},
        )
        assert "cursor" in denied["error"].lower()
        more = run_tool(
            fake_openai, rpc, "ListLinkedInCompanyPosts", {**args, "cursor": result["next_cursor"]}
        )
        assert more["posts"][0]["text"] == "A company launch"
        assert requests[-1].url.params["page"] == "2"
        assert len(requests) == 2


def test_youtube_transcript_preserves_selected_source_timing_and_missing_state(
    scrape_browser: tuple[TestClient, list[httpx.Request]], fake_openai: FakeOpenAI
) -> None:
    browser, requests = scrape_browser
    with browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        account = rpc.call(
            "connection.add_key",
            {"connector": "scrapecreators", "key": KEY, "settings": {"youtube_transcripts": "yes"}},
        )["connection"]["id"]
        args = {"connection": account, "video": "https://youtu.be/Video12345_", "language": "en"}
        result = run_tool(fake_openai, rpc, "ReadYouTubeTranscript", args)
        assert result["id"] == "Video12345_"
        assert result["url"] == "https://www.youtube.com/watch?v=Video12345_"
        assert result["segments"][0]["start_ms"] == 160
        assert result["segments"][0]["end_ms"] == 1920
        assert result["language"] == "English"
        assert result["text_type"] == "timed_segments"
        missing = run_tool(
            fake_openai, rpc, "ReadYouTubeTranscript", {**args, "video": "NoText1234_"}
        )
        assert missing["availability"] == "missing"
        assert missing["usage"]["provider_units"] == 0
        wrong = run_tool(
            fake_openai, rpc, "ReadYouTubeTranscript", {**args, "language": "invalid language"}
        )
        assert "language" in wrong["error"]
        assert len(requests) == 2


def test_a_linkedin_routine_reads_the_public_company_its_instruction_names(
    scrape_browser: tuple[TestClient, list[httpx.Request]], fake_openai: FakeOpenAI
) -> None:
    import time

    from tests.fakes.fake_openai import ToolCall

    browser, requests = scrape_browser
    with browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        account = rpc.call(
            "connection.add_key",
            {"connector": "scrapecreators", "key": KEY, "settings": {"linkedin": "yes"}},
        )["connection"]["id"]
        routine = rpc.call(
            "routine.save",
            {
                "name": "Public Acme changes",
                "instruction": (
                    "Check the public LinkedIn company Acme via API; report new launch "
                    "announcements"
                ),
                "trigger": {"kind": "schedule", "cron": "0 9 * * *", "timezone": "UTC"},
            },
        )["routine"]
        fake_openai.reply(ToolCall("ReadLinkedInCompany", {"connection": account, "slug": "acme"}))
        fake_openai.reply("No relevant announcement today.")
        started = rpc.call("routine.run", {"routine_id": routine["id"]})
        deadline = time.monotonic() + HANG_GUARD
        while True:
            card = rpc.call("execution.get", {"task_id": started["task_id"]})["card"]
            if card["task"]["status"] == "completed":
                break
            assert time.monotonic() < deadline
            time.sleep(0.02)
        assert card["task"]["result"] == "No relevant announcement today."
        assert requests[-1].url.path == "/v1/linkedin/company"
        assert (
            rpc.call("cost.read", {"task_id": started["task_id"]})["research_usage"][0][
                "provider_units"
            ]
            == 1
        )


def test_a_linkedin_routine_reads_a_public_target_its_instruction_doesnt_name_as_chat_does(
    scrape_browser: tuple[TestClient, list[httpx.Request]], fake_openai: FakeOpenAI
) -> None:
    import time

    from tests.fakes.fake_openai import ToolCall

    browser, requests = scrape_browser
    with browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        account = rpc.call(
            "connection.add_key",
            {"connector": "scrapecreators", "key": KEY, "settings": {"linkedin": "yes"}},
        )["connection"]["id"]
        routine = rpc.call(
            "routine.save",
            {
                "name": "Competitor launches",
                "instruction": "Check our competitors' public LinkedIn pages; report new launches",
                "trigger": {"kind": "schedule", "cron": "0 9 * * *", "timezone": "UTC"},
            },
        )["routine"]
        fake_openai.reply(
            ToolCall(
                "ReadLinkedInCompany", {"connection": account, "slug": "acme"}, call_id="outside"
            )
        )
        fake_openai.reply("Read the other company too.")
        started = rpc.call("routine.run", {"routine_id": routine["id"]})
        deadline = time.monotonic() + HANG_GUARD
        while True:
            card = rpc.call("execution.get", {"task_id": started["task_id"]})["card"]
            if card["task"]["status"] == "completed":
                break
            assert time.monotonic() < deadline
            time.sleep(0.02)
        outputs = {
            item["call_id"]: json.loads(item["output"])
            for item in conversation(fake_openai.requests[-1])
            if item.get("type") == "function_call_output"
        }
        # No LinkedIn or provider term limits unattended public reads to named targets
        # (docs/adr/2026-10-11-public-linkedin-routines-select-exact-api-targets.md).
        assert "error" not in outputs["outside"]
        assert [request.url.path for request in requests] == ["/v1/linkedin/company"]


def test_paid_research_refuses_unreviewed_retention_before_http(
    scrape_browser: tuple[TestClient, list[httpx.Request]],
    fake_openai: FakeOpenAI,
) -> None:
    browser, requests = scrape_browser
    paths.config_file().write_text(
        paths.config_file().read_text().replace("fixture-contract-only", "''")
    )
    with browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        connection = rpc.call(
            "connection.add_key", {"connector": "scrapecreators", "key": KEY, "settings": {}}
        )["connection"]
        result = run_tool(
            fake_openai,
            rpc,
            "ReadTikTokProfile",
            {"handle": "acme", "connection": connection["id"]},
        )
        assert "retention" in result["error"].lower()
        assert requests == []


def test_correction_during_paid_rate_limit_wait_prevents_another_dispatch(
    scrape_browser: tuple[TestClient, list[httpx.Request]],
    fake_openai: FakeOpenAI,
    research_wait: Hold,
) -> None:
    from tests.api.tool_runs import tool_output

    browser, requests = scrape_browser
    with browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        connection = rpc.call(
            "connection.add_key",
            {"connector": "scrapecreators", "key": KEY, "settings": {"tiktok": "yes"}},
        )["connection"]["id"]
        fake_openai.reply(
            ToolCall(
                "ReadTikTokProfile",
                {"handle": "busy", "connection": connection},
                call_id="busy-research",
            )
        )
        fake_openai.reply("The original research stopped after your correction.")
        session = rpc.call("session.create")["session_id"]
        rpc.call("prompt.submit", {"session_id": session, "text": "Research this public profile"})
        research_wait.wait_reached()
        correction = rpc.send(
            "prompt.submit",
            {
                "session_id": session,
                "text": "Stop paid research; just summarize what you already know",
            },
        )
        rpc.call("session.list")
        research_wait.release()
        rpc.answer(correction)
        rpc.events_until_complete()
        assert len(requests) == 1
        assert "corrected" in tool_output(fake_openai, "busy-research")["error"]
