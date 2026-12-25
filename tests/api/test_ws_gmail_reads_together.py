"""Several emails read in one step: Gmail threads side by side, their results in the order called;
every other read of mail, and any write, one at a time as before."""

import asyncio
import json
from collections import Counter
from datetime import timedelta
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from tests.api.conftest import Waits
from tests.api.google_accounts import connect_google, connect_microsoft
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft, OutlookMail
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation
from tests.fakes.google_data import Mail
from tests.waits import HANG_GUARD

pytestmark = pytest.mark.usefixtures("streaming_chat")

type Json = dict[str, Any]

GMAIL = "rowan@example.com"
SECOND_GMAIL = "rowan@acme.example"
OUTLOOK = "rowan@contoso.com"
IDS = [f"t{number}" for number in range(8)]


class Watched:
    """A fake provider's requests: the most in flight at once per host, each held until `together`
    are there, then answered last asked first."""

    def __init__(
        self, monkeypatch: pytest.MonkeyPatch, fake: httpx.AsyncBaseTransport, *, together: int
    ) -> None:
        self.most: Counter[str] = Counter()
        self.paths: list[str] = []
        self._open: Counter[str] = Counter()
        self._together = together
        self._full = asyncio.Event()
        self._answer = fake.handle_async_request
        monkeypatch.setattr(fake, "handle_async_request", self._handle)

    async def _handle(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host
        self.paths.append(f"{request.method} {request.url.path.rsplit('/me/', 1)[-1]}")
        self._open[host] += 1
        self.most[host] = max(self.most[host], self._open[host])
        try:
            if "/threads/" in request.url.path or "/me/messages" in request.url.path:
                async with asyncio.timeout(HANG_GUARD):
                    if self.most[host] >= self._together:
                        self._full.set()
                    await self._full.wait()
                number = request.url.path[-1]
                await asyncio.sleep(0.005 * (9 - int(number)) if number.isdigit() else 0.01)
            return await self._answer(request)
        finally:
            self._open[host] -= 1


def read(thread_id: str, account: str = GMAIL, call_id: str = "") -> ToolCall:
    return ToolCall(
        "ReadEmailThread",
        {"thread_id": thread_id, "account": account},
        call_id=call_id or f"read-{thread_id}",
    )


def results(fake_openai: FakeOpenAI) -> list[tuple[str, Json]]:
    """Each result as the model's last request holds it, in its order there."""
    return [
        (item["call_id"], json.loads(item["output"]))
        for item in conversation(fake_openai.requests[-1])
        if item["type"] == "function_call_output"
    ]


def run_step(fake_openai: FakeOpenAI, rpc: Rpc, *calls: ToolCall) -> list[tuple[str, Json]]:
    fake_openai.reply(*calls)
    fake_openai.reply("Done.")
    rpc.submit(rpc.call("session.create")["session_id"], "Read them")
    return results(fake_openai)


@pytest.fixture
def gmail(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> None:
    connect_google(rpc, browser, fake_google, GMAIL)
    fake_google.mailbox(GMAIL).add(
        *(Mail(each, "Priya <priya@acme.com>", f"Deal {each}", text=f"Body {each}") for each in IDS)
    )


@pytest.mark.usefixtures("gmail")
def test_gmail_threads_are_read_side_by_side_and_answered_in_the_order_called(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle, monkeypatch: pytest.MonkeyPatch
) -> None:
    watched = Watched(monkeypatch, fake_google, together=8)

    found = run_step(fake_openai, rpc, *(read(each) for each in IDS))

    assert watched.most["gmail.googleapis.com"] == 8
    assert [call_id for call_id, _ in found] == [f"read-{each}" for each in IDS]
    assert [answer["messages"][0]["text"] for _, answer in found] == [f"Body {i}" for i in IDS]


@pytest.mark.usefixtures("gmail")
def test_one_thread_that_is_gone_leaves_the_others_read(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    found = run_step(fake_openai, rpc, read("t0"), read("gone"), read("t1"))

    assert [call_id for call_id, _ in found] == ["read-t0", "read-gone", "read-t1"]
    assert ["error" in answer for _, answer in found] == [False, True, False]


@pytest.mark.usefixtures("gmail")
def test_an_expired_token_is_refreshed_once_for_all_of_them(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.expire_access(GMAIL)

    found = run_step(fake_openai, rpc, *(read(each) for each in IDS))

    assert fake_google.refreshes == 1
    assert all("messages" in answer for _, answer in found)


@pytest.mark.usefixtures("gmail")
def test_a_signed_out_account_leaves_the_other_accounts_read(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, SECOND_GMAIL)
    fake_google.mailbox(SECOND_GMAIL).add(Mail("s1", "Raj <raj@acme.com>", "Hi", text="Second"))
    fake_google.revoke_sign_in(GMAIL)

    found = run_step(fake_openai, rpc, read("t0"), read("s1", SECOND_GMAIL), read("t1"), read("t2"))

    assert "needs reconnecting" in found[0][1]["error"]
    assert found[1][1]["messages"][0]["text"] == "Second"
    assert found[2][1] == found[0][1]
    assert "needs reconnecting" in found[3][1]["error"]


class PerMinute:
    """Gmail's published quota (https://developers.google.com/workspace/gmail/api/reference/quota):
    6,000 units in any minute for a user, a full thread costing 120; over it, a 403 that is charged
    too. `spent` of them went just now to something else."""

    def __init__(
        self, monkeypatch: pytest.MonkeyPatch, fake: FakeGoogle, clock: MovableClock, *, spent: int
    ) -> None:
        self.refused = 0
        self.asked = 0
        self._clock = clock
        self._sent = [(clock.now, spent)]
        self._answer = fake.handle_async_request
        monkeypatch.setattr(fake, "handle_async_request", self._handle)

    async def _handle(self, request: httpx.Request) -> httpx.Response:
        if "/threads/" not in request.url.path:
            return await self._answer(request)
        minute_ago = self._clock.now - timedelta(minutes=1)
        self._sent = [each for each in self._sent if each[0] > minute_ago]
        self._sent.append((self._clock.now, 120))
        self.asked += 1
        if sum(units for _, units in self._sent) <= 6000:
            return await self._answer(request)
        self.refused += 1
        said = {"message": "User rate limit exceeded", "domain": "usageLimits"}
        errors = [{**said, "reason": "userRateLimitExceeded"}]
        return httpx.Response(403, json={"error": {"code": 403, **said, "errors": errors}})


@pytest.mark.usefixtures("gmail")
def test_a_used_up_quota_is_asked_again_by_one_read_not_by_all_of_them(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_google: FakeGoogle,
    clock: MovableClock,
    waits: Waits,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    quota = PerMinute(monkeypatch, fake_google, clock, spent=5760)

    found = run_step(fake_openai, rpc, *(read(each) for each in IDS))

    assert [answer["thread_id"] for _, answer in found] == IDS
    assert all("messages" in answer for _, answer in found)
    # Two fit. The other six are refused once each, then the earliest climbs the waits alone.
    assert waits == [2, 10, 30, 65]
    assert (quota.asked, quota.refused) == (8 + 6 + 3, 6 + 3)
    [google] = rpc.call("connection.list")["connections"]
    assert google["state"] == "connected"


@pytest.mark.usefixtures("gmail")
@pytest.mark.parametrize("retry_after", [None, 7])
def test_a_busy_gmail_is_waited_out_and_every_thread_still_read(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_google: FakeGoogle,
    waits: Waits,
    retry_after: int | None,
) -> None:
    fake_google.busy_gmail(GMAIL, times=8, retry_after=retry_after)

    found = run_step(fake_openai, rpc, *(read(each) for each in IDS))

    assert waits == [retry_after or 2]
    assert [answer["thread_id"] for _, answer in found] == IDS


@pytest.mark.usefixtures("gmail")
def test_after_a_busy_answer_threads_are_read_one_at_a_time_for_two_minutes(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_google: FakeGoogle,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_google.busy_gmail(GMAIL, times=1)
    run_step(fake_openai, rpc, read("t0"))

    careful = Watched(monkeypatch, fake_google, together=1)
    run_step(fake_openai, rpc, *(read(each) for each in IDS))
    assert careful.most["gmail.googleapis.com"] == 1

    clock.now += timedelta(minutes=2)
    watched = Watched(monkeypatch, fake_google, together=8)
    run_step(fake_openai, rpc, *(read(each) for each in IDS))
    assert watched.most["gmail.googleapis.com"] == 8


@pytest.mark.usefixtures("gmail")
def test_past_sixteen_threads_in_a_minute_the_rest_are_read_one_at_a_time(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_google: FakeGoogle,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for _ in range(2):
        watched = Watched(monkeypatch, fake_google, together=8)
        run_step(fake_openai, rpc, *(read(each) for each in IDS))
        assert watched.most["gmail.googleapis.com"] == 8

    careful = Watched(monkeypatch, fake_google, together=1)
    found = run_step(fake_openai, rpc, *(read(each) for each in IDS))
    assert careful.most["gmail.googleapis.com"] == 1
    assert [answer["thread_id"] for _, answer in found] == IDS

    clock.now += timedelta(minutes=1)
    watched = Watched(monkeypatch, fake_google, together=8)
    run_step(fake_openai, rpc, *(read(each) for each in IDS))
    assert watched.most["gmail.googleapis.com"] == 8


@pytest.mark.usefixtures("gmail")
def test_stop_ends_every_read_at_once(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle, waits: Waits
) -> None:
    waits.hold = Hold()
    fake_google.busy_gmail(GMAIL, times=1, retry_after=30)
    fake_openai.reply(*(read(IDS[n % 8], call_id=f"r{n}") for n in range(12)))
    session_id = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session_id, "text": "Read them"})
    waits.hold.wait_reached()

    stopped = rpc.call("session.interrupt", {"session_id": session_id})
    events = rpc.events_until_complete()

    assert stopped == {"status": "interrupted"}
    assert events[-1]["payload"]["status"] == "interrupted"
    asked = len(fake_google.gmail_reads(GMAIL))
    assert asked <= 8
    waits.hold.release()
    rpc.call("connection.list")
    assert len(fake_google.gmail_reads(GMAIL)) == asked


@pytest.mark.usefixtures("gmail")
def test_outlook_threads_are_still_read_one_at_a_time(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_microsoft: FakeMicrosoft,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, OUTLOOK)
    box = fake_microsoft.mailbox(OUTLOOK)
    box.add(
        *(
            OutlookMail(f"m{n}", f"o{n}", "Raj <raj@acme.com>", f"Hi {n}", text="Hi")
            for n in range(3)
        )
    )
    outlook = Watched(monkeypatch, fake_microsoft, together=1)
    google = Watched(monkeypatch, fake_google, together=2)

    found = run_step(
        fake_openai,
        rpc,
        *(read(f"o{n}", OUTLOOK) for n in range(3)),
        read("t0"),
        read("t1"),
    )

    assert outlook.most["graph.microsoft.com"] == 1
    assert google.most["gmail.googleapis.com"] == 2
    assert [answer["thread_id"] for _, answer in found] == ["o0", "o1", "o2", "t0", "t1"]


@pytest.mark.usefixtures("gmail")
def test_a_search_or_a_write_between_reads_keeps_its_place(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle, monkeypatch: pytest.MonkeyPatch
) -> None:
    watched = Watched(monkeypatch, fake_google, together=1)
    write = ToolCall(
        "SaveEmailDraft",
        {"to": ["raj@acme.com"], "subject": "Hi", "body": "Hello.", "account": GMAIL},
        call_id="draft",
    )

    found = run_step(
        fake_openai,
        rpc,
        read("t0"),
        read("t1"),
        write,
        read("t2"),
        read("t3"),
        ToolCall("SearchEmailThreads", {"words": "deal"}, call_id="search"),
    )

    assert [call_id for call_id, _ in found] == [
        "read-t0",
        "read-t1",
        "draft",
        "read-t2",
        "read-t3",
        "search",
    ]
    asked = watched.paths
    assert set(asked[:2]) == {"GET threads/t0", "GET threads/t1"}
    assert asked.index("POST drafts") < min(asked.index(f"GET threads/{i}") for i in ("t2", "t3"))
    assert asked.index("GET threads") > max(asked.index(f"GET threads/{i}") for i in ("t2", "t3"))
