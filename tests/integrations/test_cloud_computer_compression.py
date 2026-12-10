"""Engine-side gzip request negotiation and `/terminal/status` output omission."""

import gzip
import json

import httpx
import pytest

from atlas.integrations.cloud_computer import CloudComputer
from atlas.integrations.cloud_computer_http import ACCEPT_GZIP_HEADER
from atlas.integrations.cloud_computer_types import Asker

pytestmark = pytest.mark.anyio


async def test_request_body_is_gzipped_only_after_server_advertises_support() -> None:
    seen: list[tuple[str, str | None, bytes]] = []
    advertise = False

    def server(request: httpx.Request) -> httpx.Response:
        seen.append((request.url.path, request.headers.get("content-encoding"), request.content))
        headers = {ACCEPT_GZIP_HEADER: "1"} if advertise else {}
        if request.url.path == "/tasks/claim":
            return httpx.Response(200, json={}, headers=headers)
        raw = (
            gzip.decompress(request.content)
            if request.headers.get("content-encoding") == "gzip"
            else request.content
        )
        body = json.loads(raw)
        return httpx.Response(
            200,
            json={"path": body["path"], "bytes": len(body["content"]), "created": True},
            headers=headers,
        )

    asker = Asker("chat", "chat", "task-1", 1)
    large_content = "compressible payload line 0123456789\n" * 300
    computer = CloudComputer("http://cloud.test", "test-key", transport=httpx.MockTransport(server))
    try:
        # Before server advertises support, large POST stays uncompressed (older server compat).
        await computer.files("write", {"path": "work/a.txt", "content": large_content}, asker)
        assert seen[-1][0] == "/files/write"
        assert seen[-1][1] is None
        uncompressed_size = len(seen[-1][2])

        # Once server responds with X-Atlas-Accept-Gzip: 1, large POSTs are gzipped.
        advertise = True
        await computer.files("write", {"path": "work/b.txt", "content": "small"}, asker)
        assert seen[-1][1] is None  # small payload stays uncompressed

        await computer.files("write", {"path": "work/c.txt", "content": large_content}, asker)
        assert seen[-1][0] == "/files/write"
        assert seen[-1][1] == "gzip"
        compressed_size = len(seen[-1][2])
        assert compressed_size < uncompressed_size // 5
    finally:
        await computer.aclose()


async def test_managed_command_polling_omits_running_output_and_strips_on_older_servers() -> None:
    status_bodies: list[dict[str, object]] = []
    polls = 0
    now = 0.0

    def server(request: httpx.Request) -> httpx.Response:
        nonlocal polls
        if request.url.path == "/tasks/claim":
            return httpx.Response(200, json={})
        if request.url.path == "/terminal/start":
            return httpx.Response(200, json={"status": "running", "output": ""})
        assert request.url.path == "/terminal/status"
        body = json.loads(request.content)
        status_bodies.append(body)
        polls += 1
        if polls < 3:
            return httpx.Response(200, json={"status": "running", "output": ""})
        return httpx.Response(
            200, json={"status": "completed", "exit_code": 0, "output": "final output"}
        )

    async def wait(seconds: float) -> None:
        nonlocal now
        now += seconds

    asker = Asker("chat", "chat", "task-1", 1)
    computer = CloudComputer(
        "http://cloud.test",
        "test-key",
        transport=httpx.MockTransport(server),
        wait=wait,
        clock=lambda: now,
    )
    try:
        result = await computer.run("long task", 30, asker, command_id="cmd-1")
        assert result.output == "final output"
        assert all(body.get("include_output") is False for body in status_bodies)

        # Direct command_status call does not omit output.
        status_bodies.clear()
        await computer.command_status("cmd-1", asker)
        assert "include_output" not in status_bodies[0]
    finally:
        await computer.aclose()


async def test_older_server_rejecting_include_output_is_remembered_without_repeated_422s() -> None:
    status_bodies: list[dict[str, object]] = []
    polls = 0
    now = 0.0

    def server(request: httpx.Request) -> httpx.Response:
        nonlocal polls
        if request.url.path == "/tasks/claim":
            return httpx.Response(200, json={})
        if request.url.path == "/terminal/start":
            return httpx.Response(200, json={"status": "running", "output": ""})
        assert request.url.path == "/terminal/status"
        body = json.loads(request.content)
        status_bodies.append(body)
        if "include_output" in body:
            unknown = {"type": "extra_forbidden", "loc": ["body", "include_output"], "msg": "Extra"}
            return httpx.Response(422, json={"detail": [unknown]})
        polls += 1
        if polls < 3:
            return httpx.Response(200, json={"status": "running", "output": "partial"})
        return httpx.Response(200, json={"status": "completed", "exit_code": 0, "output": "done"})

    async def wait(seconds: float) -> None:
        nonlocal now
        now += seconds

    asker = Asker("chat", "chat", "task-1", 1)
    computer = CloudComputer(
        "http://cloud.test",
        "test-key",
        transport=httpx.MockTransport(server),
        wait=wait,
        clock=lambda: now,
    )
    try:
        result = await computer.run("long task", 30, asker, command_id="cmd-old")
        assert result.output == "done"
    finally:
        await computer.aclose()

    # Only the very first poll included `include_output`; subsequent polls omitted it immediately.
    assert [("include_output" in body) for body in status_bodies] == [True, False, False, False]
