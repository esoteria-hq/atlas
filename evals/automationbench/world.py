"""The AutomationBench world from Atlas's side: its server lives in the atlas-bench repo
(`worlds/automationbench/`), started once per run in its own Python 3.13 project, then one task's
world loaded at a time, its APIs called, its checks read."""

import subprocess
import threading
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol, cast

import httpx

type Json = dict[str, Any]

BENCH_REPO = Path.home() / "code" / "atlas-bench"


@dataclass(frozen=True)
class Task:
    domain: str
    example_id: int
    name: str
    # AutomationBench's house rules its checks assume (list only what was acted on, don't ask).
    rules: str
    request: str
    now: datetime
    apps: list[str]
    user_address: str


@dataclass(frozen=True)
class Asked:
    method: str
    url: str
    params: Json
    body: Any = None


class Simulation(Protocol):
    def fetch(self, asked: Asked) -> str: ...

    def score(self) -> Json: ...


class World:
    """The running server. One call at a time, as its single world allows."""

    def __init__(self, base: str, *, transport: httpx.BaseTransport | None = None) -> None:
        self._http = httpx.Client(base_url=base, timeout=120, transport=transport)
        self._lock = threading.Lock()

    def _post(self, path: str, body: Json) -> Any:
        with self._lock:
            response = self._http.post(path, json=body)
        answer = response.json()
        if response.is_error:
            raise RuntimeError(f"AutomationBench {path}: {answer.get('error')}")
        return answer

    def tasks(self, domains: list[str]) -> list[Json]:
        """Every task of `domains`: domain, example_id, task_name, apps."""
        return list(self._post("/tasks", {"domains": domains}))

    def load(self, domain: str, example_id: int) -> Task:
        loaded = self._post("/load", {"domain": domain, "example_id": example_id})
        now = datetime.fromisoformat(str(loaded["current_time"]))
        if now.tzinfo is None:
            now = now.replace(tzinfo=UTC)
        return Task(
            domain,
            example_id,
            str(loaded["task_name"]),
            str(loaded["system"]),
            str(loaded["request"]),
            now,
            [str(app) for app in loaded["apps"]],
            str(loaded["user_address"]),
        )

    def fetch(self, asked: Asked) -> str:
        """AutomationBench's answer to the call: always text, its errors inside it."""
        answer = self._post(
            "/fetch",
            {"method": asked.method, "url": asked.url, "params": asked.params, "body": asked.body},
        )
        return str(answer["text"])

    def score(self) -> Json:
        """The loaded task's checks on its world now: partial_credit, passed, assertions."""
        return dict(self._post("/score", {}))

    def meta(self) -> Json:
        """Server provenance from `POST /meta`, or `{}` on older servers without it."""
        try:
            with self._lock:
                response = self._http.post("/meta", json={})
            if response.is_error:
                return {}
            data: Any = response.json()
            return dict(cast(Json, data)) if isinstance(data, dict) else {}
        except (httpx.HTTPError, ValueError):
            return {}


@contextmanager
def started(bench_repo: Path, world: str = "automationbench") -> Generator[World]:
    """The server from the atlas-bench checkout at `bench_repo`, for as long as the block runs."""
    project = bench_repo / "worlds" / world
    if not (project / "world_server.py").is_file():
        raise FileNotFoundError(
            f"no atlas-bench world {world!r} at {bench_repo}: clone esoteria-hq/atlas-bench"
        )
    server = subprocess.Popen(
        [
            "uv",
            "run",
            "--quiet",
            "--project",
            str(project),
            "python",
            "-I",
            str(project / "world_server.py"),
        ],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert server.stdout is not None
        port = server.stdout.readline().strip()
        if not port.isdigit():
            raise RuntimeError("the AutomationBench server didn't start")
        yield World(f"http://127.0.0.1:{port}")
    finally:
        server.terminate()
        server.wait()
