"""A cloud computer conformance step the service answers unexpectedly fails with the status and
the service's reason, so CI's log says why it was refused."""

import http.server
import importlib.util
import json
import sys
import threading
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

import pytest

CONFORMANCE = Path(__file__).parents[1] / "infra/cloud-computer/conformance"


class _Answering(http.server.BaseHTTPRequestHandler):
    status = 409
    body: dict[str, object] = {}

    def do_POST(self) -> None:
        # Read the request first: a socket closed with unread bytes resets, cutting a long answer.
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        answer = json.dumps(self.body).encode()
        self.send_response(self.status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(answer)))
        self.end_headers()
        self.wfile.write(answer)

    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture
def conformance(monkeypatch: pytest.MonkeyPatch) -> Iterator[ModuleType]:
    """The conformance's run.py, asking a stand-in service that answers as `_Answering` says."""
    monkeypatch.setattr(sys, "path", [str(CONFORMANCE), *sys.path])
    specification = importlib.util.spec_from_file_location(
        "cloud_computer_conformance_run", CONFORMANCE / "run.py"
    )
    assert specification and specification.loader
    run = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(run)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Answering)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(run, "SERVICE", f"http://127.0.0.1:{server.server_address[1]}")
    try:
        yield run
    finally:
        server.shutdown()
        server.server_close()


def test_a_refused_step_says_the_path_status_and_reason(
    conformance: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    reason = "A protected or unverifiable app surface paused capture. Use Take over for login."
    monkeypatch.setattr(_Answering, "status", 409)
    monkeypatch.setattr(_Answering, "body", {"error": reason})

    with pytest.raises(AssertionError) as refused:
        conformance.ask("/screen/hand-back", {"task_id": "dock"}, "key", expect=200)

    assert "/screen/hand-back" in str(refused.value)
    assert "409" in str(refused.value)
    assert reason in str(refused.value)


def test_the_expected_answer_comes_back_as_before(
    conformance: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_Answering, "status", 409)
    monkeypatch.setattr(_Answering, "body", {"error": "taken over"})

    assert conformance.ask("/computer/observe", {}, "key", expect=409) == (
        409,
        {"error": "taken over"},
    )


def test_an_unexpected_picture_is_named_not_dumped_into_the_log(
    conformance: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_Answering, "status", 200)
    monkeypatch.setattr(
        _Answering, "body", {"window_class": "Mousepad", "jpeg_base64": "A" * 1_000_000}
    )

    with pytest.raises(AssertionError) as unexpected:
        conformance.ask("/computer/observe", {}, "key", expect=409)

    assert "200" in str(unexpected.value)
    assert "Mousepad" in str(unexpected.value)
    assert len(str(unexpected.value)) < 2_000
