"""Pages WebFetch reads in one step through Atlas's Chrome: the step's web reads run at the same
time (`tool_batches.TOGETHER`), the browser reads only the page in its tab in front, and a page
takes a moment to load, yet each address comes back with its own page."""

import asyncio

import httpx
import pytest

from tests.api.cloud_computers import name_atlas_chrome
from tests.api.rpc import Rpc
from tests.api.tool_results import result_item, tools_own
from tests.fakes.fake_cloud_computer import FakeCloudComputer, Json
from tests.fakes.fake_cloud_computer_files import answer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, in_session

TITLES = {
    "https://example.com/": "Example Domain",
    "https://httpbin.org/html": "Herman Melville - Moby-Dick",
    "https://www.iana.org/": "Internet Assigned Numbers Authority",
}


class PagesThatLoad(FakeCloudComputer):
    """Atlas's Chrome as it is: opening a page puts it in the tab in front at once, then loads
    for a moment, and reading answers whatever page is in front."""

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        response = await super().handle_async_request(request)
        if request.url.path == "/browser/navigate":
            await asyncio.sleep(0.2)
        return response

    def answer(self, path: str, body: Json) -> httpx.Response:
        if path != "/browser/read":
            return super().answer(path, body)
        [front] = self.tabs
        return answer(200, {"url": front.url, "title": front.title, "markdown": f"# {front.title}"})


@pytest.fixture
def fake_cloud_computer() -> FakeCloudComputer:
    return PagesThatLoad()


@pytest.fixture(autouse=True)
def atlas_chrome() -> None:
    name_atlas_chrome()


def test_pages_read_at_once_each_come_back_as_their_own(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    for url, title in TITLES.items():
        fake_cloud_computer.page(url, title=title, snapshot=title)
    session_id = rpc.call("session.create")["session_id"]
    reads = {f"read-{n}": url for n, url in enumerate(TITLES)}
    fake_openai.reply(
        *(ToolCall("WebFetch", {"url": url}, call_id=call) for call, url in reads.items()),
        when=in_session(session_id),
    )
    fake_openai.reply("Done.", when=in_session(session_id))

    rpc.submit(session_id, "Read example.com, httpbin.org/html and iana.org; give each title")

    read = {
        url: [
            (page["url"], page["text"])
            for page in tools_own(result_item(fake_openai, call))["pages"]
        ]
        for call, url in reads.items()
    }
    assert read == {url: [(url, f"# {title}")] for url, title in TITLES.items()}
