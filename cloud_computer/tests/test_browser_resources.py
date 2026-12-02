"""Observed links and raw documents retain exact bytes through checked, task-owned transfers."""

import functools
import http.server
import socket
import threading
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import cast
from urllib.parse import urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from tests.conftest import service_on
from tests.test_browser_pixels import OWNER
from tests.test_working_a_page import ref_of


@pytest.fixture
def service(data_dir: Path) -> Iterator[TestClient]:
    with service_on(data_dir, give_up_after=25) as client:
        yield client


class _ResourceHandler(http.server.BaseHTTPRequestHandler):
    def __init__(
        self,
        request: socket.socket,
        client_address: tuple[str, int],
        server: http.server.HTTPServer,
        *,
        counts: dict[str, int],
        released: threading.Event,
    ) -> None:
        self._counts, self._released = counts, released
        super().__init__(request, client_address, server)

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        self._counts[path] = self._counts.get(path, 0) + 1
        if path.startswith("/raw-"):
            self.raw_document(path)
            return
        if path == "/":
            port = cast(http.server.HTTPServer, self.server).server_port
            body = (
                "<title>Resource fixture</title><a href='/file?token=private-query-729' "
                "download='leads.csv'>Authenticated export</a>"
                "<a id='blob' download='leads.csv'>Blob export</a>"
                "<a href='/redirect' download='redirect.csv'>Redirect export</a>"
                f"<a href='http://localhost:{port}/file' download='foreign.csv'>"
                "Foreign export</a>"
                "<a href='/big' download='big.csv'>Large export</a>"
                "<a href='/unknown-big' download='big.csv'>Unknown size export</a>"
                "<a href='/slow' download='slow.csv'>Slow export</a>"
                "<a href='/broken' download='broken.csv'>Incomplete export</a>"
                "<script>document.querySelector('#blob').href=URL.createObjectURL(new Blob(["
                "String.fromCharCode(110,97,109,101,10,80,114,105,121,97,10)],"
                "{type:'text/csv'}));</script>"
            ).encode()
            self.send_response(200)
            self.send_header(
                "Set-Cookie",
                "fixture_session=private-cookie-729; HttpOnly; SameSite=Strict; Path=/",
            )
            self.send_header("Content-Type", "text/html")
        elif path in {"/raw.txt", "/other.txt"}:
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            if self.path.endswith("?sandbox=1"):
                self.send_header("Content-Security-Policy", "default-src 'none'; sandbox")
                if "fixture_session=private-cookie-729" in self.headers.get("Cookie", ""):
                    self._counts["raw_cookie_requests"] = (
                        self._counts.get("raw_cookie_requests", 0) + 1
                    )
            body = b"# Actual file\nNo download link is present.\n"
        elif path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "/file")
            body = b""
        elif path == "/file" and "fixture_session=private-cookie-729" in self.headers.get(
            "Cookie", ""
        ):
            self.send_response(200)
            body = b"name\nPriya\n"
        elif path == "/slow":
            self.send_response(200)
            self.send_header("Content-Length", "11")
            self.end_headers()
            try:
                self.wfile.write(b"name\n")
                self.wfile.flush()
                time.sleep(0.6)
                self.wfile.write(b"Priy")
                self.wfile.flush()
                if not self._released.wait(30):
                    self.close_connection = True
                    return
                self.wfile.write(b"a\n")
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass
            return
        elif path in {"/big", "/unknown-big"}:
            self.send_response(200)
            body = b"x" * 256
        elif path == "/broken":
            self.send_response(200)
            self.send_header("Content-Length", "100")
            body = b"short"
        else:
            self.send_response(403)
            body = b"no"
        if path not in {"/broken", "/unknown-big"}:
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        self.close_connection = True

    def raw_document(self, path: str) -> None:
        fetching = self._counts[path] > 1
        kind = path.removeprefix("/raw-").removesuffix(".txt") if fetching else "file"
        self.send_response(302 if kind == "redirect" else 200)
        self.send_header("Content-Security-Policy", "default-src 'none'; sandbox")
        self.send_header("Content-Type", "text/html" if kind == "html" else "text/plain")
        if kind == "redirect":
            self.send_header("Location", "/file")
        if kind == "compressed":
            self.send_header("Content-Encoding", "gzip")
        body = b"x" * 256 if kind == "large" else b"name\nPriya\n"
        if kind != "unknown-big":
            self.send_header("Content-Length", "100" if kind == "broken" else str(len(body)))
        if kind == "unknown-big":
            body = b"x" * 256
        if kind == "headers":
            self._released.wait(30)
        self.end_headers()
        try:
            if kind == "slow":
                self.wfile.write(body[:5])
                self.wfile.flush()
                self._released.wait(30)
                body = body[5:]
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass
        self.close_connection = True

    def do_POST(self) -> None:
        self._counts["release"] = 1
        self._released.set()
        self.send_response(204)
        self.end_headers()

    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture
def resource_site() -> Iterator[tuple[str, dict[str, int]]]:
    counts: dict[str, int] = {}
    released = threading.Event()

    handler = functools.partial(_ResourceHandler, counts=counts, released=released)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", counts
    finally:
        released.set()
        server.shutdown()
        server.server_close()
        thread.join()


def resource(service: TestClient, site: str, label: str) -> dict[str, object]:
    assert service.post("/tasks/claim", json=OWNER).status_code == 200
    opened = service.post("/browser/navigate", json={**OWNER, "url": site})
    assert opened.status_code == 200, opened.text
    return {**OWNER, "ref": ref_of(opened.json(), "link", label)}


@pytest.mark.parametrize("sandboxed", [False, True])
@pytest.mark.parametrize("name", [None, "requested-raw.txt"])
def test_current_raw_document_download_preserves_bytes_without_a_link(
    service: TestClient,
    resource_site: tuple[str, dict[str, int]],
    sandboxed: bool,
    name: str | None,
) -> None:
    site, counts = resource_site
    assert service.post("/tasks/claim", json=OWNER).status_code == 200
    assert service.post("/browser/navigate", json={**OWNER, "url": site}).status_code == 200
    url = site + "/raw.txt" + ("?sandbox=1" if sandboxed else "")
    opened = service.post("/browser/navigate", json={**OWNER, "url": url})
    assert opened.status_code in ((200, 502, 504) if sandboxed else (200,)), opened.text
    target = {**OWNER, **({"name": name} if name else {})}
    evidence = service.post("/browser/resource-evidence", json=target)
    assert evidence.status_code == 200, evidence.text
    assert evidence.json()["context"]["credentials"] == ("omit" if sandboxed else "same-origin"), (
        evidence.text
    )
    fetched = service.post(
        "/browser/fetch-file", json={**target, "expected_evidence": evidence.json()["digest"]}
    )
    assert fetched.status_code == 200, fetched.text
    [file] = fetched.json()["download_updates"]
    assert file["name"] == (name or "raw.txt")
    assert file["path"] == "downloads/" + (name or "raw.txt")
    actual = service.post(
        "/files/read",
        json={"task_id": OWNER["task_id"], "epoch": OWNER["epoch"], "path": file["path"]},
    )
    assert actual.status_code == 200, actual.text
    assert actual.content == b"# Actual file\nNo download link is present.\n"
    assert counts["/raw.txt"] == 2
    if sandboxed:
        assert counts["raw_cookie_requests"] == 1
    if name:
        repeated = service.post(
            "/browser/fetch-file", json={**target, "expected_evidence": evidence.json()["digest"]}
        )
        assert repeated.status_code == 200, repeated.text
        assert repeated.json()["download_updates"][0]["path"] == "downloads/requested-raw (1).txt"
        assert (
            service.post(
                "/files/read",
                json={"task_id": OWNER["task_id"], "epoch": OWNER["epoch"], "path": file["path"]},
            ).content
            == actual.content
        )


@pytest.mark.parametrize(
    "kind", ["redirect", "html", "compressed", "large", "unknown-big", "broken"]
)
def test_sandboxed_public_document_rejects_changed_or_incomplete_responses(
    service: TestClient, resource_site: tuple[str, dict[str, int]], kind: str
) -> None:
    site, counts = resource_site
    assert service.post("/tasks/claim", json=OWNER).status_code == 200
    service.post("/browser/navigate", json={**OWNER, "url": site + f"/raw-{kind}.txt"})
    target = {**OWNER, "max_bytes": 128}
    evidence = service.post("/browser/resource-evidence", json=target)
    assert evidence.status_code == 200, evidence.text
    fetched = service.post(
        "/browser/fetch-file", json={**target, "expected_evidence": evidence.json()["digest"]}
    )
    assert fetched.status_code == 200, fetched.text
    assert not fetched.json()["download_updates"]
    [row] = service.post("/downloads/status", json=OWNER).json()["downloads"]
    assert row["state"] == "failed" and row["file"] is None
    assert counts[f"/raw-{kind}.txt"] == 2 and counts.get("/file", 0) == 0


@pytest.mark.parametrize("change", ["page", "name"])
def test_current_document_download_refuses_changed_scope_before_fetching(
    service: TestClient, resource_site: tuple[str, dict[str, int]], change: str
) -> None:
    site, counts = resource_site
    assert service.post("/tasks/claim", json=OWNER).status_code == 200
    assert (
        service.post("/browser/navigate", json={**OWNER, "url": site + "/raw.txt"}).status_code
        == 200
    )
    evidence = service.post("/browser/resource-evidence", json=OWNER)
    assert evidence.status_code == 200, evidence.text
    if change == "page":
        assert (
            service.post(
                "/browser/navigate", json={**OWNER, "url": site + "/other.txt"}
            ).status_code
            == 200
        )
    refused = service.post(
        "/browser/fetch-file",
        json={
            **OWNER,
            "expected_evidence": evidence.json()["digest"],
            **({"name": "changed.txt"} if change == "name" else {}),
        },
    )
    assert refused.status_code == 409, refused.text
    assert counts["/raw.txt"] == 1
    assert service.post("/downloads/status", json=OWNER).json()["downloads"] == []


def test_current_html_page_requires_its_actual_file_control_instead_of_downloading_html(
    service: TestClient, resource_site: tuple[str, dict[str, int]]
) -> None:
    site, counts = resource_site
    assert service.post("/tasks/claim", json=OWNER).status_code == 200
    assert service.post("/browser/navigate", json={**OWNER, "url": site}).status_code == 200
    refused = service.post("/browser/resource-evidence", json=OWNER)
    assert refused.status_code == 400, refused.text
    assert "HTML" in refused.json()["error"]
    assert counts["/"] == 1
    assert service.post("/downloads/status", json=OWNER).json()["downloads"] == []


@pytest.mark.parametrize("label", ["Authenticated export", "Blob export"])
def test_context_resources_verify_actual_bytes_and_keep_duplicate_destinations(
    service: TestClient, resource_site: tuple[str, dict[str, int]], label: str
) -> None:
    site, counts = resource_site
    target = resource(service, site, label)
    paths: list[str] = []
    for _ in range(2):
        evidence = service.post("/browser/resource-evidence", json=target)
        assert evidence.status_code == 200, evidence.text
        assert (
            "private-cookie-729" not in evidence.text and "private-query-729" not in evidence.text
        )
        fetched = service.post(
            "/browser/fetch-file", json={**target, "expected_evidence": evidence.json()["digest"]}
        )
        assert fetched.status_code == 200, fetched.text
        [file] = fetched.json()["download_updates"]
        paths.append(file["path"])
        assert (
            service.post(
                "/files/read",
                json={"task_id": OWNER["task_id"], "epoch": OWNER["epoch"], "path": file["path"]},
            ).content
            == b"name\nPriya\n"
        )
        status = service.post("/downloads/status", json=OWNER)
        assert status.status_code == 200 and status.json()["downloads"][-1]["state"] == "completed"
        assert "private-cookie-729" not in fetched.text
    assert len(set(paths)) == 2
    assert counts.get("/file", 0) == (2 if label == "Authenticated export" else 0)


def test_foreign_and_stale_observed_sources_never_start_a_transfer(
    service: TestClient, resource_site: tuple[str, dict[str, int]]
) -> None:
    site, counts = resource_site
    target = resource(service, site, "Foreign export")
    refused = service.post("/browser/resource-evidence", json=target)
    assert refused.status_code == 400, refused.text
    target = resource(service, site, "Authenticated export")
    evidence = service.post("/browser/resource-evidence", json=target)
    assert evidence.status_code == 200, evidence.text
    assert service.post("/browser/history", json={**OWNER, "action": "refresh"}).status_code == 200
    refused = service.post(
        "/browser/fetch-file", json={**target, "expected_evidence": evidence.json()["digest"]}
    )
    assert refused.status_code == 409, refused.text
    assert counts.get("/file", 0) == 0


@pytest.mark.parametrize(
    "label", ["Redirect export", "Large export", "Unknown size export", "Incomplete export"]
)
def test_invalid_or_incomplete_transfers_report_failure_without_a_completed_file(
    service: TestClient, resource_site: tuple[str, dict[str, int]], label: str
) -> None:
    site, counts = resource_site
    target = {**resource(service, site, label), "max_bytes": 128}
    evidence = service.post("/browser/resource-evidence", json=target)
    assert evidence.status_code == 200, evidence.text
    fetched = service.post(
        "/browser/fetch-file", json={**target, "expected_evidence": evidence.json()["digest"]}
    )
    assert fetched.status_code == 200, fetched.text
    assert not fetched.json()["download_updates"]
    [row] = service.post("/downloads/status", json=OWNER).json()["downloads"]
    assert row["state"] == "failed" and row["file"] is None
    assert counts.get("/file", 0) == 0


def _progressing(service: TestClient, finished: Callable[[], bool]) -> dict[str, object]:
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        status = service.post("/downloads/status", json=OWNER)
        assert status.status_code == 200, status.text
        rows = status.json()["downloads"]
        if rows and rows[-1]["received"] > 0 and rows[-1]["state"] == "progressing":
            assert rows[-1]["file"] is None
            return rows[-1]
        assert not finished(), f"Transfer ended before partial progress: {rows}"
        time.sleep(0.05)
    raise AssertionError("No retained partial transfer progress was observed")


def test_polling_a_progressing_context_transfer_does_not_issue_another_get(
    service: TestClient, resource_site: tuple[str, dict[str, int]]
) -> None:
    site, counts = resource_site
    target = resource(service, site, "Slow export")
    evidence = service.post("/browser/resource-evidence", json=target)
    assert evidence.status_code == 200, evidence.text
    with ThreadPoolExecutor() as pool:
        action = pool.submit(
            service.post,
            "/browser/fetch-file",
            json={**target, "expected_evidence": evidence.json()["digest"]},
        )
        try:
            first = _progressing(service, action.done)
            second = _progressing(service, action.done)
            assert first["id"] == second["id"] and counts["/slow"] == 1
        finally:
            assert httpx.post(site + "/release").status_code == 204
        result = action.result(timeout=6)
    assert result.status_code == 200, result.text
    [file] = result.json()["download_updates"]
    content = service.post(
        "/files/read", json={"task_id": OWNER["task_id"], "epoch": 1, "path": file["path"]}
    )
    assert content.status_code == 200 and content.content == b"name\nPriya\n"
    assert counts["/slow"] == 1


@pytest.mark.parametrize("interruption", ["stop", "take-over"])
@pytest.mark.parametrize("source", ["link", "sandboxed-document"])
def test_context_transfer_interruption_aborts_without_late_completion_or_replay(
    service: TestClient, resource_site: tuple[str, dict[str, int]], interruption: str, source: str
) -> None:
    site, counts = resource_site
    target = resource(service, site, "Slow export")
    if source == "sandboxed-document":
        service.post("/browser/navigate", json={**OWNER, "url": site + "/raw-slow.txt"})
        target = dict(OWNER)
    evidence = service.post("/browser/resource-evidence", json=target)
    assert evidence.status_code == 200, evidence.text
    with ThreadPoolExecutor() as pool:
        action = pool.submit(
            service.post,
            "/browser/fetch-file",
            json={**target, "expected_evidence": evidence.json()["digest"]},
        )
        try:
            _progressing(service, action.done)
            endpoint = "/tasks/stop" if interruption == "stop" else "/screen/take-over"
            assert (
                service.post(
                    endpoint,
                    json=OWNER if interruption == "stop" else {"task_id": OWNER["task_id"]},
                ).status_code
                == 200
            )
            result = action.result(timeout=4)
            assert result.status_code in (409, 503, 504), result.text
        finally:
            assert httpx.post(site + "/release").status_code == 204
    rows = service.post("/downloads/status", json=OWNER).json()["downloads"]
    assert rows[-1]["state"] == "unknown" and rows[-1]["file"] is None
    path, gets = ("/raw-slow.txt", 2) if source == "sandboxed-document" else ("/slow", 1)
    assert counts[path] == gets


def test_stopping_a_sandboxed_public_transfer_waiting_for_headers_cancels_its_only_get(
    service: TestClient, resource_site: tuple[str, dict[str, int]]
) -> None:
    site, counts = resource_site
    assert service.post("/tasks/claim", json=OWNER).status_code == 200
    service.post("/browser/navigate", json={**OWNER, "url": site + "/raw-headers.txt"})
    evidence = service.post("/browser/resource-evidence", json=OWNER)
    assert evidence.status_code == 200, evidence.text
    with ThreadPoolExecutor() as pool:
        action = pool.submit(
            service.post,
            "/browser/fetch-file",
            json={**OWNER, "expected_evidence": evidence.json()["digest"]},
        )
        try:
            deadline = time.monotonic() + 5
            while counts["/raw-headers.txt"] < 2 and time.monotonic() < deadline:
                time.sleep(0.05)
            assert counts["/raw-headers.txt"] == 2 and not action.done()
            assert service.post("/tasks/stop", json=OWNER).status_code == 200
            stopped = action.result(timeout=4)
            assert stopped.status_code in (409, 503, 504), stopped.text
        finally:
            assert httpx.post(site + "/release").status_code == 204
    [row] = service.post("/downloads/status", json=OWNER).json()["downloads"]
    assert row["state"] == "unknown" and row["file"] is None
    assert counts["/raw-headers.txt"] == 2


@pytest.mark.parametrize(
    "invalid",
    [
        {"ref": True},
        {"max_bytes": 0},
        {"max_bytes": 50000001},
        {"url": "https://foreign.test/file"},
        {"headers": {"Cookie": "private"}},
        {"name": "../escape.txt"},
        {"name": "nested\\escape.txt"},
        {"name": ""},
        {"name": True},
    ],
)
def test_resource_requests_cannot_add_arbitrary_urls_headers_or_exceed_limits(
    service: TestClient, invalid: dict[str, object]
) -> None:
    for endpoint in ("/browser/resource-evidence", "/browser/fetch-file"):
        refused = service.post(endpoint, json={**OWNER, "ref": 1, **invalid})
        assert refused.status_code == 422, refused.text
        assert "private" not in refused.text


def test_context_transfer_timeout_retains_unknown_without_a_partial_file(
    data_dir: Path, resource_site: tuple[str, dict[str, int]]
) -> None:
    site, counts = resource_site
    with service_on(data_dir, give_up_after=3) as service:
        target = resource(service, site, "Slow export")
        evidence = service.post("/browser/resource-evidence", json=target)
        assert evidence.status_code == 200, evidence.text
        try:
            result = service.post(
                "/browser/fetch-file",
                json={**target, "expected_evidence": evidence.json()["digest"]},
            )
        finally:
            assert httpx.post(site + "/release").status_code == 204
        assert result.status_code == 504, result.text
        [row] = service.post("/downloads/status", json=OWNER).json()["downloads"]
        assert row["state"] == "unknown" and row["file"] is None
        assert counts["/slow"] == 1


def test_a_replaced_download_directory_cannot_redirect_browser_context_bytes(
    service: TestClient, resource_site: tuple[str, dict[str, int]], data_dir: Path, tmp_path: Path
) -> None:
    site, counts = resource_site
    target = resource(service, site, "Authenticated export")
    evidence = service.post("/browser/resource-evidence", json=target)
    assert evidence.status_code == 200, evidence.text
    roots = list(data_dir.glob("tasks/*/downloads"))
    assert len(roots) == 1
    downloads = roots[0]
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "sentinel").write_bytes(b"unchanged")
    downloads.rename(downloads.with_name("held-downloads"))
    downloads.symlink_to(outside, target_is_directory=True)
    result = service.post(
        "/browser/fetch-file", json={**target, "expected_evidence": evidence.json()["digest"]}
    )
    assert result.status_code in (400, 502), result.text
    assert counts.get("/file", 0) == 0
    assert sorted(path.name for path in outside.iterdir()) == ["sentinel"]
    assert (outside / "sentinel").read_bytes() == b"unchanged"
