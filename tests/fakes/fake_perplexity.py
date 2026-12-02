"""Scripted fake of Perplexity's Monitor and Search APIs, served to the engine's clients
in-process.

The fake is an httpx transport, like the fake Tavily: `fake.client()` is the engine's
`WebMonitors` on it, waiting without sleeping (each wait recorded in `fake.waits`),
`fake.searcher()` the engine's `PerplexitySearch` on it, and `fake.requests` records every
request in order (method, path, body and idempotency key).

    fake.found("acme pricing", Found("Acme pricing", "https://acme.com/pricing", "Team: $40",
               "2026-11-20"))

A search (`POST /search`) answers the results scripted for its query, at most its `max_results`,
each `Found`'s `published` as the result's `date` (none otherwise).
`fake.monitors` holds each monitor made, by id, with its status (active, paused or deleted) and
its runs.

    fake.finds("Acme funding round", Finding("chg_1", "https://news.example/acme", "Acme raises",
               "Acme raised $20M", "2026-11-20", 0.9))

A run started now is queued and finishes when it is next asked for (after `fake.gets_to_finish`
asks), finding what was scripted for its monitor's query and nothing a run of that monitor found
before (Perplexity's dedupe); `fake.never_finish` keeps every run running. `fake.fail_next_run(
message)` fails the next run to finish; `fake.under_way_next()` answers the next run-now as if a
run were already under way (409 run_in_progress, naming it). `fake.refuse_next(status, code)`
answers the next request with Perplexity's error; a request without the fake's key (`KEY`) is
refused as Perplexity refuses it (401).
"""

import json
from dataclasses import dataclass, field
from typing import Any

import httpx

from atlas.integrations.perplexity_monitors import Finding, WebMonitors
from atlas.integrations.perplexity_search import PerplexitySearch
from atlas.integrations.tavily import Found

KEY = "pplx-test-key"


@dataclass(frozen=True)
class Recorded:
    method: str
    path: str
    body: dict[str, Any]
    once: str | None


@dataclass
class FakeRun:
    id: str
    status: str = "queued"
    asked: int = 0
    changes: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])
    error: dict[str, Any] | None = None

    def shown(self) -> dict[str, Any]:
        shown: dict[str, Any] = {
            "id": self.id,
            "object": "monitor_run",
            "status": self.status,
            "changes": self.changes,
        }
        if self.error is not None:
            shown["error"] = self.error
        return shown


@dataclass
class FakeMonitor:
    id: str
    body: dict[str, Any]
    status: str = "active"
    runs: list[FakeRun] = field(default_factory=list[FakeRun])

    @property
    def query(self) -> str:
        return str(self.body["targets"][0]["query"])

    def under_way(self) -> FakeRun | None:
        return next((run for run in self.runs if run.status in {"queued", "running"}), None)


class FakePerplexity(httpx.AsyncBaseTransport):
    def __init__(self) -> None:
        self.requests: list[Recorded] = []
        self.monitors: dict[str, FakeMonitor] = {}
        self.waits: list[float] = []
        self.gets_to_finish = 1
        self.never_finish = False
        self._found: dict[str, list[Finding]] = {}
        self._searched: dict[str, list[Found]] = {}
        self._made: dict[str, str] = {}
        self._refusals: list[tuple[int, str, int | None]] = []
        self._failures: list[str] = []
        self._under_way_next = False

    def client(self) -> WebMonitors:
        """The engine's `WebMonitors` on this fake, with the fake's key."""

        async def wait(seconds: float) -> None:
            self.waits.append(seconds)

        return WebMonitors(KEY, transport=self, wait=wait)

    def searcher(self) -> PerplexitySearch:
        """The engine's `PerplexitySearch` on this fake, with the fake's key."""
        return PerplexitySearch(KEY, transport=self)

    def found(self, query: str, *results: Found) -> None:
        """What a search for `query` answers, best first."""
        self._searched[query] = list(results)

    def finds(self, query: str, *findings: Finding) -> None:
        """What the next runs of a monitor searching `query` find (each new to that monitor)."""
        self._found.setdefault(query, []).extend(findings)

    def refuse_next(self, status: int, code: str = "", *, retry_after: int | None = None) -> None:
        """Refuse the next request with `status` and the reason `code`; a 429 says how many
        seconds to wait in its Retry-After, as Perplexity's does."""
        self._refusals.append((status, code, retry_after))

    def fail_next_run(self, message: str) -> None:
        self._failures.append(message)

    def under_way_next(self) -> None:
        self._under_way_next = True

    def live(self) -> list[FakeMonitor]:
        """The monitors not deleted, oldest first."""
        return [m for m in self.monitors.values() if m.status != "deleted"]

    def asked(self, method: str, ending: str) -> list[Recorded]:
        """The requests of `method` whose path ends with `ending`, in order."""
        return [r for r in self.requests if r.method == method and r.path.endswith(ending)]

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        await request.aread()
        body: dict[str, Any] = json.loads(request.content) if request.content else {}
        self.requests.append(
            Recorded(request.method, request.url.path, body, request.headers.get("idempotency-key"))
        )
        if request.headers.get("authorization") != f"Bearer {KEY}":
            return _error(401, "invalid_api_key")
        if self._refusals:
            status, code, retry_after = self._refusals.pop(0)
            refused = _error(status, code or "api_error")
            if retry_after is not None:
                refused.headers["Retry-After"] = str(retry_after)
            return refused
        if request.method == "POST" and request.url.path == "/search":
            return _ok(self._search(body))
        parts = request.url.path.removeprefix("/v1/monitors").strip("/").split("/")
        if request.method == "POST" and parts == [""]:
            return self._create(body, request.headers.get("idempotency-key"))
        monitor = self.monitors.get(parts[0])
        if monitor is None or monitor.status == "deleted":
            return _error(404, "not_found")
        match request.method, parts[1:]:
            case "POST", ["resume"]:
                if monitor.status != "paused":
                    return _error(409, "invalid_state")
                monitor.status = "active"
                return _ok(self._shown(monitor))
            case "POST", ["pause"]:
                monitor.status = "paused"
                for run in monitor.runs:
                    if run.status == "queued":
                        run.status = "skipped"
                return _ok(self._shown(monitor))
            case "DELETE", []:
                monitor.status = "deleted"
                return _ok({"id": monitor.id, "object": "monitor", "deleted": True})
            case "POST", ["run"]:
                return self._run_now(monitor)
            case "GET", ["runs", run_id]:
                run = next((r for r in monitor.runs if r.id == run_id), None)
                if run is None:
                    return _error(404, "not_found")
                self._asked(monitor, run)
                return _ok(run.shown())
            case "GET", ["runs"]:
                limit = min(100, int(request.url.params.get("limit", "20")))
                newest = list(reversed(monitor.runs))
                after = request.url.params.get("after")
                if after:
                    newest = newest[[r.id for r in newest].index(after) + 1 :]
                return _ok(
                    {
                        "object": "list",
                        "data": [run.shown() for run in newest[:limit]],
                        "has_more": len(newest) > limit,
                    }
                )
            case _:
                return _error(404, "not_found")

    def _create(self, body: dict[str, Any], once: str | None) -> httpx.Response:
        if once and once in self._made:
            return _ok(self._shown(self.monitors[self._made[once]]))
        monitor = FakeMonitor(f"mon_{len(self.monitors) + 1}", body)
        # A new monitor starts its first run at once, as Perplexity's does.
        monitor.runs.append(FakeRun(f"run_{monitor.id}_1", "running"))
        self.monitors[monitor.id] = monitor
        if once:
            self._made[once] = monitor.id
        return _ok(self._shown(monitor))

    def _run_now(self, monitor: FakeMonitor) -> httpx.Response:
        if monitor.status != "active":
            return _error(409, "invalid_state")
        if self._under_way_next:
            self._under_way_next = False
            monitor.runs.append(FakeRun(f"run_{monitor.id}_{len(monitor.runs) + 1}", "running"))
        if (under_way := monitor.under_way()) is not None:
            return httpx.Response(
                409,
                json={
                    "error": {
                        "message": "A run is already in progress.",
                        "type": "run_in_progress",
                        "code": 409,
                        "current_run_id": under_way.id,
                    }
                },
            )
        run = FakeRun(f"run_{monitor.id}_{len(monitor.runs) + 1}")
        monitor.runs.append(run)
        return httpx.Response(202, json=run.shown())

    def _asked(self, monitor: FakeMonitor, run: FakeRun) -> None:
        if run.status not in {"queued", "running"}:
            return
        run.asked += 1
        run.status = "running"
        if self.never_finish or run.asked < self.gets_to_finish:
            return
        if self._failures:
            run.status = "failed"
            run.error = {"code": "search_failed", "message": self._failures.pop(0)}
            return
        before = {c["url"] for r in monitor.runs for c in r.changes}
        found = [f for f in self._found.get(monitor.query, []) if f.url not in before]
        run.status = "succeeded"
        run.changes = [_change(f) for f in found]

    def _search(self, body: dict[str, Any]) -> dict[str, Any]:
        found = self._searched.get(body["query"], [])[: body.get("max_results", 10)]
        results: list[dict[str, Any]] = []
        for each in found:
            result = {"title": each.title, "url": each.url, "snippet": each.snippet}
            if each.published:
                result["date"] = each.published
            results.append({**result, "last_updated": "2026-11-24"})
        return {"id": f"search_{len(self.requests)}", "results": results}

    def _shown(self, monitor: FakeMonitor) -> dict[str, Any]:
        return {"id": monitor.id, "object": "monitor", "status": monitor.status, **monitor.body}


def _change(finding: Finding) -> dict[str, Any]:
    change: dict[str, Any] = {
        "id": finding.id,
        "type": "search_result",
        "url": finding.url,
        "title": finding.title,
        "confidence": finding.confidence,
        "snippet": finding.snippet,
    }
    if finding.published_at:
        change["published_at"] = finding.published_at
    return change


def _ok(body: dict[str, Any]) -> httpx.Response:
    return httpx.Response(200, json=body)


def _error(status: int, reason: str) -> httpx.Response:
    """Perplexity's refusal as it really sends one: the reason in `type`, the status in `code`."""
    return httpx.Response(
        status, json={"error": {"message": reason, "type": reason, "code": status}}
    )
