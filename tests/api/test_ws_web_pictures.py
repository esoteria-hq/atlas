"""Pictures from the web, Grok Bot's way: WebSearch's `images` brings Tavily's pictures for a
query, each with what it shows and the page it is on; with a cloud computer Atlas downloads one
there and attaches it, and with none WebFetch keeps a picture the search found as the task's file,
which the chat shows."""

import httpx
import pytest

from atlas.integrations import web_pictures
from atlas.integrations.tavily import KEY_NAME, Found, FoundPicture
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Json, Rpc
from tests.api.tool_runs import tool_output
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_tavily import KEY, FakeTavily

BRIDGE = "https://upload.example.org/golden-gate.jpg"
SUNSET = "https://cdn.example.com/photos/7731?w=1200"
PAGE = "https://en.wikipedia.org/wiki/Golden_Gate_Bridge"
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64


@pytest.fixture(autouse=True)
def pictures(monkeypatch: pytest.MonkeyPatch, fake_tavily: FakeTavily) -> list[httpx.Request]:
    """Tavily finds two pictures of the bridge, one on a result's page; the web serves them."""
    monkeypatch.setenv(KEY_NAME, KEY)
    fake_tavily.found(
        "golden gate bridge", Found("Golden Gate Bridge", PAGE, "A suspension bridge")
    )
    fake_tavily.pictures(
        "golden gate bridge",
        FoundPicture(BRIDGE, "The bridge in fog", PAGE),
        FoundPicture(SUNSET, "The bridge at sunset", None),
    )
    fetched: list[httpx.Request] = []

    def serve(request: httpx.Request) -> httpx.Response:
        fetched.append(request)
        if str(request.url) == SUNSET:
            return httpx.Response(200, content=b"<html>not a picture</html>")
        return httpx.Response(200, content=JPEG, headers={"content-type": "image/jpeg"})

    monkeypatch.setattr(web_pictures, "transport", lambda: httpx.MockTransport(serve))
    return fetched


def run_tools(
    fake_openai: FakeOpenAI, rpc: Rpc, *calls: tuple[str, Json]
) -> tuple[str, list[Json]]:
    for number, (name, arguments) in enumerate(calls):
        fake_openai.reply(ToolCall(name, arguments, call_id=f"call-{number}"))
    fake_openai.reply("Done.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "Find me a picture of the Golden Gate Bridge")
    return session_id, [tool_output(fake_openai, f"call-{n}") for n in range(len(calls))]


SEARCH = ("WebSearch", {"search_term": "golden gate bridge", "images": True})


def test_a_search_for_pictures_brings_each_with_what_it_shows_and_its_page(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_tavily: FakeTavily
) -> None:
    _, [found] = run_tools(fake_openai, rpc, SEARCH)

    [request] = fake_tavily.requests
    assert (request.body["include_images"], request.body["include_image_descriptions"]) == (
        True,
        True,
    )
    assert found["images"] == [
        {"url": BRIDGE, "description": "The bridge in fog", "page": PAGE},
        {"url": SUNSET, "description": "The bridge at sunset"},
    ]


def test_a_plain_search_asks_for_no_pictures(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_tavily: FakeTavily
) -> None:
    _, [found] = run_tools(fake_openai, rpc, ("WebSearch", {"search_term": "golden gate bridge"}))

    assert fake_tavily.requests[0].body["include_images"] is False
    assert "images" not in found


def test_with_no_cloud_computer_a_found_picture_is_kept_and_shows_in_the_chat(
    fake_openai: FakeOpenAI, rpc: Rpc, pictures: list[httpx.Request]
) -> None:
    session_id, [found, kept] = run_tools(fake_openai, rpc, SEARCH, ("WebFetch", {"url": BRIDGE}))

    assert "keep it with WebFetch on its url" in found["message"]
    assert kept["message"] == "Kept golden-gate.jpg from the web; it shows in the chat."
    [file] = rpc.call("artifact.list", {"session_id": session_id})["files"]
    assert (file["name"], file["media_type"], file["size"]) == (
        "golden-gate.jpg",
        "image/jpeg",
        len(JPEG),
    )
    assert [str(request.url) for request in pictures] == [BRIDGE]
    # Wikimedia refuses a program that doesn't say who it is.
    assert pictures[0].headers["user-agent"] == "Atlas/1.0 (+https://esoteria.ai)"


def test_an_address_that_gives_no_picture_is_refused_and_nothing_is_kept(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id, [_, refused] = run_tools(fake_openai, rpc, SEARCH, ("WebFetch", {"url": SUNSET}))

    assert "didn't give a PNG, JPEG, GIF or WebP picture" in refused["error"]
    assert rpc.call("artifact.list", {"session_id": session_id})["files"] == []


def test_only_a_picture_the_search_found_is_fetched_by_the_engine(
    fake_openai: FakeOpenAI, rpc: Rpc, pictures: list[httpx.Request]
) -> None:
    _, [read] = run_tools(fake_openai, rpc, ("WebFetch", {"url": BRIDGE}))

    assert pictures == []
    assert "error" in read


def test_with_a_cloud_computer_the_picture_is_downloaded_there_as_grok_bot_does(
    fake_openai: FakeOpenAI, rpc: Rpc, pictures: list[httpx.Request]
) -> None:
    name_cloud_computer()

    _, [found, _] = run_tools(fake_openai, rpc, SEARCH, ("WebFetch", {"url": BRIDGE}))

    assert "download it to your cloud computer with Shell" in found["message"]
    assert pictures == []
