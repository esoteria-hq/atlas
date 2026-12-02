"""Scripted fake of Clay's public API (v0), served to the engine's HTTP client in-process.

The fake is an httpx transport, so there is no network and no port: the engine's Clay provider is
built on it (`fake.provider()`), and `fake.requests` records every request in order (its method,
path, query, the key it carried and the JSON body it sent).

    fake = FakeClay()
    fake.add_workspace("ws-1", "Acme Research", key="clay-key", user="u-1", email="priya@acme.com")
    fake.add_function("ws-1", "t_research")             # the rep's Atlas research function
    fake.add_function("ws-1", "t_closed", api=False)    # one whose API access is off
    fake.set_balance("ws-1", 2_500, actions=10_000)     # data credits and actions left

Clay answers as its public API does (read 2026-10-10, ticket 09's answer): every request carries
the key as `clay-api-key`; errors are `{"message": ...}`. `GET /public/v0/me` answers the key's
user and workspace; `GET /public/v0/credits/balance` the workspace's `balance` and, when set,
`action_execution_balance`. `POST /public/v0/routines/{routine_id}/run-batch/upload-url` mints
an upload address (`upload_url`, `file_id`) for a function the workspace has with API access on,
404 otherwise; `routine_id` is `function:` and the function's `t_...` id.

The research run: `POST /public/v0/routines/{routine_id}/run` takes 1 to 100 `items` (400
otherwise, 404 for a function it can't run) and answers 202 with a `routine_run_id`;
`GET /public/v0/routines/run/{id}/results` answers 202 with `total` and `finished` until the run
is done, then 200 `complete` with `data`, each item `complete` with its outputs or `failed` with
Clay's message. A run is done once `fake.complete(run_id, results)` gives each item's outputs by
its id (an item left out fails), or, for every run, once `fake.research(answers, polls=n)` is set
and the run's results were read `n` times before: each item is answered by its
`inputs.company_domain` (outputs from `answers`, Clay's message from `failures`, else "No
result."). The balance drops by `credits_each` for each item answered as its run is done.
`fake.runs` holds each run's items and how often its results were read. `fake.end_runs(status)`
makes every run end with a status Atlas doesn't know; `fake.cut_off_starts()` drops the
connection once a run start is received (the run is made, the answer lost).

A key Clay never gave is 401, and so is one taken back later (`fake.revoke(key)`, as the rep
deleting it in Clay). `fake.shut_out(key)` answers `/me` 403, as a key whose user lost the
workspace. `fake.no_billing_access(key)` answers the balance 403, as Clay does a member without
billing access. `fake.busy(times, retry_after=)` answers the next `times` requests 429; a route
given `fake.fail(method, path, status, message)` is refused with Clay's words.
"""

import json
from dataclasses import dataclass, field
from typing import Any, cast

import httpx

from atlas.integrations.clay import clay_app
from atlas.integrations.providers import Provider
from tests.fakes.fake_openai import Hold

type Json = dict[str, Any]

PREFIX = "/public/v0"


@dataclass(frozen=True)
class Recorded:
    method: str
    path: str
    params: dict[str, str]
    # The key the request carried; empty when it carried none.
    key: str
    # The JSON body it sent; None when it sent none.
    body: Any = None


@dataclass
class _Workspace:
    id: str
    name: str | None
    balance: float = 0.0
    actions: float | None = None
    # Each function's `t_...` id, with whether its API access is on.
    functions: dict[str, bool] = field(default_factory=dict[str, bool])


@dataclass(frozen=True)
class _User:
    id: str
    email: str | None
    workspace: str


@dataclass
class _Run:
    id: str
    workspace: str
    items: list[Json]
    # Each item's outputs by its id, once the run is complete; None while it runs.
    results: dict[str, Json] | None = None
    # How many times its results were read.
    polls: int = 0
    # Each failed item's message by its id.
    failures: dict[str, str] = field(default_factory=dict[str, str])


@dataclass(frozen=True)
class _Research:
    answers: dict[str, Json]
    failures: dict[str, str]
    polls: int
    credits_each: float


class FakeClay(httpx.AsyncBaseTransport):
    def __init__(self) -> None:
        self.requests: list[Recorded] = []
        self.runs: dict[str, _Run] = {}
        self._workspaces: dict[str, _Workspace] = {}
        # Whose each key Clay gave is.
        self._keys: dict[str, _User] = {}
        self._revoked: set[str] = set()
        self._shut_out: set[str] = set()
        self._no_billing: set[str] = set()
        self._busy: list[float | None] = []
        self._failing: dict[tuple[str, str], tuple[int, str]] = {}
        self._made = 0
        self._research: _Research | None = None
        self._ending: str | None = None
        self._cut_off_starts = False
        self._first_start_hold: Hold | None = None

    def provider(self) -> Provider:
        """The engine's Clay provider, on this transport."""
        return Provider(clay_app(), httpx.AsyncClient(transport=self))

    def add_workspace(
        self,
        workspace_id: str,
        name: str | None,
        *,
        key: str,
        user: str = "u-1",
        email: str | None = None,
    ) -> None:
        self._workspaces[workspace_id] = _Workspace(workspace_id, name)
        self.add_key(workspace_id, key, user=user, email=email)

    def add_key(
        self, workspace_id: str, key: str, *, user: str = "u-1", email: str | None = None
    ) -> None:
        """A key `user` made in the workspace, as Clay's Settings → Account → API keys does."""
        self._keys[key] = _User(user, email, workspace_id)

    def add_function(self, workspace_id: str, function_id: str, *, api: bool = True) -> None:
        self._workspaces[workspace_id].functions[function_id] = api

    def set_balance(
        self, workspace_id: str, balance: float, *, actions: float | None = None
    ) -> None:
        workspace = self._workspaces[workspace_id]
        workspace.balance, workspace.actions = balance, actions

    def revoke(self, key: str) -> None:
        self._revoked.add(key)

    def shut_out(self, key: str) -> None:
        self._shut_out.add(key)

    def no_billing_access(self, key: str) -> None:
        self._no_billing.add(key)

    def busy(self, times: int = 1, *, retry_after: float | None = None) -> None:
        self._busy.extend([retry_after] * times)

    def fail(self, method: str, path: str, status: int, message: str) -> None:
        """Refuse `method` `path` (such as "/me", under `/public/v0`) with `status` and Clay's
        `message`, every time, once the key is known."""
        self._failing[(method, path)] = (status, message)

    def complete(self, run_id: str, results: dict[str, Json]) -> None:
        """The run is done: each item named has these outputs; any other failed."""
        self.runs[run_id].results = results

    def research(
        self,
        answers: dict[str, Json],
        *,
        polls: int = 0,
        failures: dict[str, str] | None = None,
        credits_each: float = 1.0,
    ) -> None:
        """Every run is done once its results were read `polls` times: each company answered by
        its domain in `answers`, refused with Clay's message by its domain in `failures`, else
        failed with "No result."; each answer spends `credits_each`."""
        self._research = _Research(answers, failures or {}, polls, credits_each)

    def end_runs(self, status: str) -> None:
        """Every run ends with `status`, which Atlas doesn't know, and no data."""
        self._ending = status

    def cut_off_starts(self) -> None:
        """Each run start is received and the run made, then the connection drops."""
        self._cut_off_starts = True

    def hold_first_start(self) -> Hold:
        """Pause the first accepted run's answer while the rep changes exclusions."""
        self._first_start_hold = Hold()
        return self._first_start_hold

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        key = request.headers.get("clay-api-key", "")
        path = request.url.path.removeprefix(PREFIX)
        sent = json.loads(request.content) if request.content else None
        self.requests.append(Recorded(request.method, path, dict(request.url.params), key, sent))
        if self._busy:
            wait = self._busy.pop(0)
            headers = {"retry-after": str(int(wait))} if wait is not None else {}
            return _error(429, "Rate limit exceeded.", headers)
        user = self._keys.get(key)
        if user is None or key in self._revoked:
            return _error(401, "Invalid API key.")
        workspace = self._workspaces[user.workspace]
        method = request.method
        if (method, path) in self._failing:
            status, message = self._failing[(method, path)]
            return _error(status, message)
        if method == "GET" and path == "/me":
            if key in self._shut_out:
                return _error(403, "You no longer have access to this workspace.")
            return httpx.Response(
                200,
                json={
                    "user": {"id": user.id, "name": None, "email": user.email},
                    "workspace": {"id": workspace.id, "name": workspace.name},
                },
            )
        if method == "GET" and path == "/credits/balance":
            if key in self._no_billing:
                return _error(403, "Billing-management access required.")
            balance: Json = {"balance": workspace.balance}
            if workspace.actions is not None:
                balance["action_execution_balance"] = workspace.actions
            return httpx.Response(200, json=balance)
        if path.startswith("/routines/run/") and path.endswith("/results") and method == "GET":
            return self._results(path.removeprefix("/routines/run/").removesuffix("/results"))
        if path.startswith("/routines/") and method == "POST":
            routine, _, action = path.removeprefix("/routines/").partition("/")
            if not self._runs_here(workspace, routine):
                return _error(404, "Routine not found.")
            if action == "run-batch/upload-url":
                self._made += 1
                return httpx.Response(
                    200,
                    json={
                        "upload_url": f"https://uploads.clay.test/{self._made}",
                        "file_id": f"file_{self._made}",
                    },
                )
            if action == "run":
                response = self._start(workspace, sent)
                if self._first_start_hold:
                    hold, self._first_start_hold = self._first_start_hold, None
                    await hold.reach()
                return response
        return _error(404, f"No route {method} {path}.")

    def _runs_here(self, workspace: _Workspace, routine: str) -> bool:
        function = routine.removeprefix("function:")
        return routine.startswith("function:") and workspace.functions.get(function, False)

    def _start(self, workspace: _Workspace, sent: Any) -> httpx.Response:
        body = cast(Json, sent) if isinstance(sent, dict) else {}
        items = cast(list[Json], body.get("items") or [])
        if not 1 <= len(items) <= 100:
            return _error(400, "items must hold 1 to 100 entries.")
        self._made += 1
        run = _Run(f"run_{self._made}", workspace.id, items)
        self.runs[run.id] = run
        if self._cut_off_starts:
            raise httpx.ReadError("The connection dropped.")
        return httpx.Response(202, json={"routine_run_id": run.id, "status": "in_progress"})

    def _results(self, run_id: str) -> httpx.Response:
        run = self.runs.get(run_id)
        if run is None:
            return _error(404, "Routine run not found.")
        total = len(run.items)
        if self._ending is not None:
            return httpx.Response(200, json={"routine_run_id": run.id, "status": self._ending})
        run.polls += 1
        research = self._research
        if run.results is None and research is not None and run.polls > research.polls:
            self._researched(run, research)
        if run.results is None:
            return httpx.Response(
                202,
                json={
                    "routine_run_id": run.id,
                    "status": "in_progress",
                    "total": total,
                    "finished": 0,
                },
            )
        data = [
            {"id": item["id"], "status": "complete", "result": run.results[item["id"]]}
            if item["id"] in run.results
            else {
                "id": item["id"],
                "status": "failed",
                "error": {"message": run.failures.get(item["id"], "No result.")},
            }
            for item in run.items
        ]
        return httpx.Response(
            200,
            json={
                "routine_run_id": run.id,
                "status": "complete",
                "total": total,
                "finished": total,
                "data": data,
            },
        )

    def _researched(self, run: _Run, research: _Research) -> None:
        run.results = {}
        for item in run.items:
            domain = str(item["inputs"].get("company_domain", ""))
            if domain in research.answers:
                run.results[item["id"]] = research.answers[domain]
            elif domain in research.failures:
                run.failures[item["id"]] = research.failures[domain]
        workspace = self._workspaces[run.workspace]
        workspace.balance -= research.credits_each * len(run.results)


def _error(status: int, message: str, headers: dict[str, str] | None = None) -> httpx.Response:
    return httpx.Response(
        status,
        content=json.dumps({"message": message}),
        headers={"content-type": "application/json", **(headers or {})},
    )
