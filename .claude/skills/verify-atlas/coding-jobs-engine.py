"""Disposable coding-jobs fixture through the real Atlas engine and built desktop.

Connects a stand-in computer (`Work MacBook`, `mac_commands`) over `/device` so `Settings › Coding`,
`CodingJobCard`, `CodingJobView`, `CodingJobDiff`, `Stop`, `Retry`, and auth-expiry recovery run
through real engine RPCs, SQLite storage, and live `coding_job.card` events with no live API keys.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import os
import sys
import time
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal, cast

import uvicorn
from fastapi import FastAPI, Request
from starlette.responses import JSONResponse
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import WebSocketException

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from card_tour import say  # beside this file, on the script's path
from fixture_model import scripted_model

from atlas import paths
from atlas.api.app import create_app
from atlas.coding_job_results import Changes, Result, from_the_mac
from atlas.store import closing_word_jobs, coding_jobs, mac_execution, sessions, tasks
from atlas.store.coding_jobs import Job
from atlas.store.db import connect as connect_db
from atlas.store.db import transaction
from atlas.store.display_metadata import DisplayMetadata
from atlas.store.sessions import Message
from tests.fakes.fake_openai import ToolCall, conversation
from tests.fakes.side_calls import is_side_call

type Json = dict[str, Any]
type JobState = Literal["waiting", "starting", "working", "done", "failed", "stopped"]
type MacTrouble = Literal["not_installed", "not_signed_in", "bad_key"]

DEVICE_ID = "verify-mac"
DEVICE_NAME = "Work MacBook"
INSTALLED_COMMANDS = frozenset({"pi", "opencode", "goose"})
LAUNCH_ASK = "Fix the login redirect loop in acme/app"
_AUTH_EXPIRED_ERROR = "Your sign-in expired (HTTP 401)."

_RUNNING_FILES: list[Json] = [
    {"path": "src/auth/callback.py", "added": 12, "removed": 3, "binary": False},
    {"path": "tests/test_callback.py", "added": 6, "removed": 1, "binary": False},
]
_RUNNING_PATCH = (
    "diff --git a/src/auth/callback.py b/src/auth/callback.py\n"
    "--- a/src/auth/callback.py\n+++ b/src/auth/callback.py\n"
    "@@ -14,7 +14,16 @@ def finish_login(state: str, next_url: str | None) -> str:\n"
    "-    if not next_url:\n-        return '/login'\n-    return next_url\n"
    "+    if not next_url or next_url.startswith('/login'):\n+        return '/home'\n"
    "+    if not next_url.startswith('/'):\n+        return '/home'\n+    return next_url\n"
)

_DIFF_FILES: list[Json] = [
    {"path": "src/api/rate_limit.py", "added": 30, "removed": 4, "binary": False},
    {"path": "tests/test_rate_limit.py", "added": 12, "removed": 3, "binary": False},
]
_DIFF_PATCH = (
    "diff --git a/src/api/rate_limit.py b/src/api/rate_limit.py\n"
    "--- a/src/api/rate_limit.py\n+++ b/src/api/rate_limit.py\n"
    "@@ -1,6 +1,14 @@\n-def build_limiter():\n-    return None\n"
    "+class RateLimiter:\n+    def __init__(self, per_minute: int = 60) -> None:\n"
    "+        self.per_minute = per_minute\n+\n"
    "+def build_limiter(per_minute: int = 60) -> RateLimiter:\n"
    "+    return RateLimiter(per_minute=per_minute)\n"
)


@dataclass
class ScriptedJob:
    job_id: str
    session_id: str
    title: str
    agent: str
    project: str
    branch: str
    state: JobState
    entries: list[Json] = field(default_factory=list)
    files: list[Json] = field(default_factory=list)
    patch: str = ""
    changes: dict[str, int] | None = None
    commits: list[dict[str, str]] = field(default_factory=list)
    summary: str = ""
    error: str | None = None
    trouble: MacTrouble | None = None
    pr_url: str | None = None

    def summary_dict(self) -> Json:
        raw = asdict(self)
        return {
            k: raw[k]
            for k in (
                "job_id",
                "session_id",
                "title",
                "agent",
                "project",
                "branch",
                "state",
                "changes",
                "pr_url",
                "error",
                "trouble",
            )
        }

    def wire_payload(self) -> Json:
        raw = asdict(self)
        keys = (
            "job_id",
            "state",
            "branch",
            "commits",
            "summary",
            "error",
            "trouble",
            "pr_url",
            "changes",
        )
        return {"folder": f"~/Atlas/coding-jobs/{self.job_id}", **{k: raw[k] for k in keys}}


class StandInComputer:
    """One stand-in Mac connected to `/device` with `mac_commands` enabled."""

    def __init__(self, port: int) -> None:
        self.port = port
        self.jobs: dict[str, ScriptedJob] = {}
        self.requests: list[Json] = []
        self.installed: set[str] = set(INSTALLED_COMMANDS)
        self._line: ClientConnection | None = None
        self._ready = asyncio.Event()
        self._task: asyncio.Task[None] | None = None
        self._closing = False

    @property
    def connected(self) -> bool:
        return self._line is not None and self._ready.is_set()

    def start_background(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._connect_loop())

    async def ensure_connected(self, timeout_s: float = 10.0) -> None:
        self.start_background()
        await asyncio.wait_for(self._ready.wait(), timeout=timeout_s)
        with connect_db() as conn:
            mac_execution.set_mode(conn, DEVICE_ID, "always", now=time.time())

    async def close(self) -> None:
        self._closing = True
        if self._line is not None:
            with contextlib.suppress(OSError, WebSocketException):
                await self._line.close()
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError, OSError, WebSocketException):
                await self._task

    async def send_ended(self, job: ScriptedJob) -> None:
        await self.ensure_connected()
        assert self._line is not None
        await self._line.send(json.dumps({"type": "coding_job_ended", "job": job.wire_payload()}))

    async def _connect_loop(self) -> None:
        uri = f"ws://127.0.0.1:{self.port}/device"
        hello = {
            "type": "hello",
            "device_id": DEVICE_ID,
            "name": DEVICE_NAME,
            "platform": "macos",
            "connectors": ["mac_commands"],
        }
        while not self._closing:
            try:
                async with connect(uri, additional_headers={"Authorization": "Bearer dev"}) as line:
                    await line.send(json.dumps(hello))
                    if json.loads(await line.recv()) != {"type": "ready"}:
                        raise RuntimeError("unexpected /device hello reply")
                    await line.send(json.dumps({"type": "active"}))
                    self._line = line
                    self._ready.set()
                    await self._serve(line)
            except asyncio.CancelledError:
                raise
            except (OSError, RuntimeError, TimeoutError, WebSocketException):
                self._line = None
                self._ready.clear()
                if self._closing:
                    return
                await asyncio.sleep(0.25)

    async def _serve(self, line: ClientConnection) -> None:
        async for raw in line:
            frame = json.loads(raw)
            if frame.get("type") != "ask":
                continue
            method, params = str(frame["method"]), cast(Json, frame.get("params") or {})
            self.requests.append({"method": method, "params": _sanitized(params)})
            answer = self._handle_ask(method, params)
            await line.send(json.dumps({"type": "answer", "id": frame["id"], "result": answer}))

    def _job_reply(self, job_id: str, state: str, job: ScriptedJob | None, **extra: Any) -> Json:
        return {
            "job_id": job_id,
            "state": state,
            "folder": f"~/Atlas/coding-jobs/{job_id}",
            "branch": job.branch if job else f"atlas/{job_id}",
            **extra,
        }

    def _handle_ask(self, method: str, params: Json) -> Json:
        job_id = str(params.get("job_id") or "")
        job = self.jobs.get(job_id)
        if method == "coding.check":
            return {
                "installed": {
                    str(c): str(c) in self.installed for c in params.get("commands") or []
                }
            }
        if method == "coding.projects":
            return {
                "folders": [
                    {
                        "name": "acme-app",
                        "path": "~/code/acme-app",
                        "branch": "main",
                        "origin": {"repo": "acme/app"},
                    }
                ]
            }
        if method == "coding.start":
            return self._ask_start(params)
        if method == "coding.transcript":
            return {
                "job_id": job_id,
                "entries": list(job.entries) if job else [],
                "cut": False,
                "diff": (job.patch or None) if job else None,
            }
        if method == "coding.diff":
            return {
                "job_id": job_id,
                "files": list(job.files) if job else [],
                "patch": job.patch if job else "",
                "truncated": False,
            }
        if method == "coding.stop":
            if job is not None:
                job.state, job.error, job.trouble = "stopped", None, None
            return self._job_reply(job_id, "stopped", job, changes=job.changes if job else None)
        if method == "coding.reply":
            return self._ask_reply(job_id, str(params.get("prompt") or ""), job)
        if method == "coding.pull_request":
            return {"job_id": job_id, "state": "open", "items": []}
        if method == "coding.open_folder":
            return {"job_id": job_id, "opened": True}
        if method == "coding.status":
            return self._job_reply(
                job_id, job.state if job else "working", job, changes=job.changes if job else None
            )
        return {"ok": True}

    def _ask_start(self, params: Json) -> Json:
        job_id = str(params["job_id"])
        job = self.jobs.get(job_id)
        if job is None:
            job = ScriptedJob(
                job_id=job_id,
                session_id="",
                title=str(params.get("title") or "Coding job"),
                agent=str(params.get("agent") or "pi"),
                project="acme/app",
                branch="fix/login-redirect",
                state="working",
                entries=_running_entries(str(params.get("prompt") or "")),
                files=list(_RUNNING_FILES),
                patch=_RUNNING_PATCH,
                changes={"added": 18, "removed": 4, "files": 2},
            )
            self.jobs[job_id] = job
        return self._job_reply(job_id, job.state, job, changes=job.changes)

    def _ask_reply(self, job_id: str, prompt: str, job: ScriptedJob | None) -> Json:
        if job is not None:
            job.state, job.error, job.trouble = "working", None, None
            job.entries.extend(
                [
                    {"role": "user", "text": prompt},
                    {
                        "role": "assistant",
                        "text": "Resumed after re-authentication and re-running the test suite.",
                        "tools": [_step("bash", "pytest -q", output="All 4 tests passed.")],
                    },
                ]
            )
        return self._job_reply(job_id, "working", job, restarted=True)


def _step(tool: str, title: str, *, status: str = "completed", output: str | None = None) -> Json:
    entry: Json = {"tool": tool, "status": status, "title": title}
    if output is not None:
        entry["output"] = output
    return entry


def _running_entries(prompt: str) -> list[Json]:
    return [
        {"role": "user", "text": prompt},
        {
            "role": "assistant",
            "text": "Found the missing `/login` guard in `finish_login`. Updating it now.",
            "tools": [
                _step("read", "src/auth/callback.py"),
                _step("edit", "src/auth/callback.py"),
                _step("bash", "pytest tests/test_callback.py", output="2 passed in 0.14s"),
            ],
        },
    ]


def _sanitized(params: Json) -> Json:
    return {k: ("<redacted>" if k in ("relay", "secrets") else v) for k, v in params.items()}


def _next_job_id() -> str:
    return f"job-{uuid.uuid4().hex[:16]}"


def _persist_job_chat(
    scripted: ScriptedJob, *, chat_title: str, user_prompt: str, atlas_reply: str, now: float
) -> None:
    with connect_db() as conn:
        sessions.create_session(
            conn, scripted.session_id, source="chat", model="gpt-6-luna", now=now
        )
        sessions.set_title(conn, scripted.session_id, chat_title, source="rep")
        user_msg_id = sessions.add_message(
            conn, scripted.session_id, Message(role="user", content=user_prompt), now=now
        )
        task = tasks.begin(
            conn,
            session_id=scripted.session_id,
            message_id=user_msg_id,
            instruction=user_prompt,
            trigger="chat",
            toolset="chat",
            owner="fixture",
            now=now,
        )
        reply_msg_id = sessions.add_message(
            conn,
            scripted.session_id,
            Message(
                role="assistant",
                content=atlas_reply,
                display_metadata=DisplayMetadata(private=True, sent=True),
            ),
            now=now + 0.001,
            task_id=task.id,
        )
        with transaction(conn):
            closing_word_jobs.keep(conn, reply_msg_id, [scripted.job_id])
        tasks.finish(conn, task, "completed", now=now + 0.002, result=atlas_reply)

        job = Job(
            job_id=scripted.job_id,
            task_id=task.id,
            agent=scripted.agent,
            place="mac",
            repo=scripted.project,
            title=scripted.title,
            work_branch=scripted.branch,
            started_at=now,
            result=None,
            device_id=DEVICE_ID,
            platform="macos",
        )
        coding_jobs.started(conn, job, give_up_at=now + 3600)
        if scripted.state in ("working", "waiting"):
            c = scripted.changes
            result = Result(
                state=scripted.state,
                branch=scripted.branch,
                changes=Changes(c["added"], c["removed"], c["files"]) if c else None,
            )
        else:
            result = from_the_mac(scripted.agent, scripted.wire_payload(), cloud_computer=False)
        coding_jobs.heard(conn, scripted.job_id, result, now=now + 0.003)


class CodingJobsFixture:
    def __init__(self, computer: StandInComputer, model: Any) -> None:
        self.computer = computer
        self.model = model
        self._counter = 0

    def _register_seeded(
        self, scripted: ScriptedJob, *, chat_title: str, user_prompt: str, atlas_reply: str
    ) -> Json:
        self._counter += 1
        self.computer.jobs[scripted.job_id] = scripted
        _persist_job_chat(
            scripted,
            chat_title=chat_title,
            user_prompt=user_prompt,
            atlas_reply=atlas_reply,
            now=time.time() + self._counter * 0.01,
        )
        return {"chat_title": chat_title, **scripted.summary_dict()}

    def _new_job(
        self, body: Json, *, title: str, branch: str, state: JobState, **extra: Any
    ) -> ScriptedJob:
        return ScriptedJob(
            job_id=_next_job_id(),
            session_id=f"coding-session-{uuid.uuid4().hex[:10]}",
            title=str(body.get("title") or title),
            agent=str(body.get("agent") or "pi"),
            project="acme/app",
            branch=str(body.get("branch") or branch),
            state=state,
            **extra,
        )

    async def seed_running(self, body: Json) -> Json:
        await self.computer.ensure_connected()
        prompt = "Fix the redirect loop after OAuth callback in acme/app."
        scripted = self._new_job(
            body,
            title="Fix login redirect loop",
            branch="fix/login-redirect",
            state="working",
            entries=_running_entries(prompt),
            files=list(_RUNNING_FILES),
            patch=_RUNNING_PATCH,
            changes={"added": 18, "removed": 4, "files": 2},
        )
        return self._register_seeded(
            scripted,
            chat_title=str(body.get("chat_title") or scripted.title),
            user_prompt=prompt,
            atlas_reply="I started a coding job on Work MacBook to fix the redirect loop.",
        )

    async def seed_diff(self, body: Json) -> Json:
        await self.computer.ensure_connected()
        job_id = body.get("job_id")
        files = cast(list[Json], body.get("files") or list(_DIFF_FILES))
        patch = str(body.get("patch") or _DIFF_PATCH)
        added = sum(int(each.get("added") or 0) for each in files)
        removed = sum(int(each.get("removed") or 0) for each in files)
        changes = {"added": added, "removed": removed, "files": len(files)}
        if isinstance(job_id, str) and job_id in self.computer.jobs:
            job = self.computer.jobs[job_id]
            job.files, job.patch, job.changes = files, patch, changes
            res = Result(
                state=job.state, branch=job.branch, changes=Changes(added, removed, len(files))
            )
            with connect_db() as conn:
                coding_jobs.observed(conn, job_id, res, now=time.time())
            return job.summary_dict()
        prompt = "Add a token-bucket rate limiter middleware to acme/app."
        scripted = self._new_job(
            body,
            title="Add rate-limit middleware",
            branch="feat/rate-limit",
            state="done",
            entries=[
                {"role": "user", "text": prompt},
                {
                    "role": "assistant",
                    "text": "Added `RateLimiter` and unit tests covering burst and steady windows.",
                    "tools": [
                        _step("write", "src/api/rate_limit.py"),
                        _step(
                            "bash", "pytest tests/test_rate_limit.py", output="3 passed in 0.19s"
                        ),
                    ],
                },
            ],
            files=files,
            patch=patch,
            changes=changes,
            commits=[
                {"sha": "a1b2c3d", "subject": "Add RateLimiter middleware"},
                {"sha": "e4f5a6b", "subject": "Add unit tests for rate limits"},
            ],
            summary="Added `RateLimiter` in `src/api/rate_limit.py` and verified all 3 tests pass.",
            pr_url="https://github.com/acme/app/pull/42",
        )
        return self._register_seeded(
            scripted,
            chat_title=str(body.get("chat_title") or scripted.title),
            user_prompt=prompt,
            atlas_reply="The rate-limit middleware is implemented and ready for review.",
        )

    async def seed_auth_expired(self, body: Json) -> Json:
        await self.computer.ensure_connected()
        job_id = body.get("job_id")
        error = str(body.get("error") or _AUTH_EXPIRED_ERROR)
        trouble = cast(MacTrouble, body.get("trouble") or "not_signed_in")
        if isinstance(job_id, str) and job_id in self.computer.jobs:
            job = self.computer.jobs[job_id]
            job.state, job.error, job.trouble = "failed", error, trouble
            await self.computer.send_ended(job)
            return job.summary_dict()
        prompt = "Fix the OAuth token refresh retry in acme/app."
        scripted = self._new_job(
            body,
            title="Repair OAuth token refresh",
            branch="fix/oauth-refresh",
            state="failed",
            entries=[
                {"role": "user", "text": prompt},
                {
                    "role": "assistant",
                    "text": "Authentication failed while calling the coding harness provider.",
                    "tools": [_step("bash", "pi --mode rpc", status="failed", output=error)],
                },
            ],
            error=error,
            trouble=trouble,
        )
        return self._register_seeded(
            scripted,
            chat_title=str(body.get("chat_title") or scripted.title),
            user_prompt=prompt,
            atlas_reply="The coding job stopped because your coding harness sign-in expired.",
        )

    async def advance(self, body: Json) -> Json:
        await self.computer.ensure_connected()
        job_id = body.get("job_id")
        if not isinstance(job_id, str) or job_id not in self.computer.jobs:
            running = [j for j in self.computer.jobs.values() if j.state == "working"]
            if not running:
                raise KeyError("No active coding job to advance; seed one first.")
            job = running[-1]
        else:
            job = self.computer.jobs[job_id]
        target = cast(JobState, body.get("state") or "done")
        if target == "working":
            job.entries.append(
                {
                    "role": "assistant",
                    "text": str(body.get("text") or "Verified the updated behavior."),
                    "tools": [_step("bash", str(body.get("step") or "pytest -q"))],
                }
            )
            return job.summary_dict()
        job.state = target
        if target == "done":
            job.error, job.trouble = None, None
            job.summary = str(
                body.get("summary") or "Completed the change and verified all tests pass."
            )
            job.commits = job.commits or [{"sha": "9f8e7d6", "subject": job.title}]
            job.pr_url = str(
                body.get("pr_url") or job.pr_url or "https://github.com/acme/app/pull/43"
            )
        elif target == "failed":
            job.error = str(body.get("error") or _AUTH_EXPIRED_ERROR)
            job.trouble = cast(MacTrouble, body.get("trouble") or "not_signed_in")
        await self.computer.send_ended(job)
        return job.summary_dict()

    def state_snapshot(self) -> Json:
        return {
            "device_connected": self.computer.connected,
            "device_id": DEVICE_ID,
            "device_name": DEVICE_NAME,
            "installed_commands": sorted(self.computer.installed),
            "jobs": {jid: job.summary_dict() for jid, job in self.computer.jobs.items()},
            "request_count": len(self.computer.requests),
        }

    def settle_snapshot(self) -> Json:
        with connect_db() as conn:
            rows = conn.execute(
                "SELECT id, status FROM tasks WHERE status IN ('ready', 'running')"
            ).fetchall()
        active = [{"id": row[0], "status": row[1]} for row in rows]
        return {"settled": not active, "active_tasks": active}

    async def await_settle(self, timeout_s: float = 10.0) -> Json:
        deadline = time.monotonic() + timeout_s
        while True:
            snap = self.settle_snapshot()
            if snap["settled"] or time.monotonic() >= deadline:
                return snap
            await asyncio.sleep(0.1)

    def evidence_snapshot(self) -> Json:
        return {
            "model_kind": (
                "scripted coding-jobs fixture: real engine and UI, no live-model judgment"
            ),
            "device_connected": self.computer.connected,
            "device_id": DEVICE_ID,
            "device_requests": list(self.computer.requests),
            "jobs": {jid: job.summary_dict() for jid, job in self.computer.jobs.items()},
            "model_requests": len(self.model.requests),
        }

    async def dispatch(self, action: str, body: Json) -> Json:
        handlers: dict[str, Callable[[Json], Any]] = {
            "seed-running": self.seed_running,
            "seed-diff": self.seed_diff,
            "seed-auth-expired": self.seed_auth_expired,
            "advance": self.advance,
            "state": lambda _body: self.state_snapshot(),
            "connect": self._connect_action,
        }
        handler = handlers.get(action)
        if handler is None:
            raise ValueError(
                f"Unknown coding-job action {action!r}; expected {', '.join(handlers)}"
            )
        result = handler(body)
        return await result if asyncio.iscoroutine(result) else result

    async def _connect_action(self, _body: Json) -> Json:
        await self.computer.ensure_connected()
        return self.state_snapshot()


def _asked_launch(body: Json) -> bool:
    items = [i for i in conversation(body) if isinstance(i, dict)]
    return (
        not is_side_call(body)
        and any(
            i.get("role") == "user" and LAUNCH_ASK in json.dumps(i, ensure_ascii=False)
            for i in items
        )
        and not any(i.get("type") == "function_call" for i in items)
    )


def _after_launch(body: Json) -> bool:
    items = [i for i in conversation(body) if isinstance(i, dict)]
    return (
        not is_side_call(body) and bool(items) and items[-1].get("type") == "function_call_output"
    )


def _launch_job_id(body: Json) -> list[str]:
    for item in reversed(conversation(body)):
        if isinstance(item, dict) and item.get("type") == "function_call_output":
            with contextlib.suppress(ValueError, TypeError):
                parsed = json.loads(str(item.get("output") or "{}"))
                if isinstance(parsed.get("job_id"), str):
                    return [parsed["job_id"]]
    return []


def _woke_after_job_end(body: Json) -> bool:
    return not is_side_call(body) and "[Coding job " in json.dumps(body, ensure_ascii=False)


def _wake_reply(body: Json) -> Json:
    text = json.dumps(body, ensure_ascii=False).lower()
    content = (
        "Your coding harness sign-in expired. Open Coding settings or sign in again,"
        " then press Retry."
        if "sign" in text and "failed" in text
        else "The coding job finished and updated the branch."
    )
    return {"content": content, "end_turn": True}


def _verify_profile_guard() -> None:
    home = paths.atlas_home().resolve()
    configured = os.environ.get("ATLAS_VERIFY_ROOT")
    verify_root = (
        Path(configured).resolve()
        if configured
        else (Path(__file__).resolve().parents[3] / ".verify").resolve()
    )
    if home.name != "home" or home.parent.parent != verify_root:
        raise ValueError("This fixture requires a disposable verify-atlas profile.")


def verification_routes(app: FastAPI, fixture: CodingJobsFixture) -> None:
    def _unauth(request: Request) -> JSONResponse | None:
        return (
            None
            if request.headers.get("authorization") == "Bearer dev"
            else JSONResponse({"error": "Unauthorized"}, status_code=401)
        )

    @app.post("/_fixture/coding-job/{action}")
    async def coding_job_post(action: str, request: Request) -> JSONResponse:
        if denied := _unauth(request):
            return denied
        raw = await request.body()
        body = cast(Json, json.loads(raw)) if raw.strip() else {}
        try:
            return JSONResponse(await fixture.dispatch(action, body))
        except (ValueError, KeyError) as error:
            return JSONResponse({"error": str(error)}, status_code=400)

    @app.get("/_fixture/coding-job/state")
    async def coding_job_state(request: Request) -> JSONResponse:
        return _unauth(request) or JSONResponse(fixture.state_snapshot())

    @app.post("/verification/scenario")
    async def scenario(request: Request) -> JSONResponse:
        if denied := _unauth(request):
            return denied
        body = cast(Json, await request.json())
        action = str(body.get("action") or body.get("scenario") or "").removeprefix("coding-job ")
        try:
            return JSONResponse(await fixture.dispatch(action, body))
        except (ValueError, KeyError) as error:
            return JSONResponse({"error": str(error)}, status_code=400)

    @app.get("/verification/evidence")
    @app.get("/_fixture/evidence")
    async def evidence(request: Request) -> JSONResponse:
        return _unauth(request) or JSONResponse(fixture.evidence_snapshot())

    @app.get("/_fixture/settle")
    @app.post("/_fixture/settle")
    async def settle(request: Request) -> JSONResponse:
        return _unauth(request) or JSONResponse(await fixture.await_settle())


def app_factory(port: int) -> FastAPI:
    _verify_profile_guard()
    model = scripted_model()
    launch_args = {
        "action": "launch",
        "folder": "~/code/acme-app",
        "where": "mac",
        "title": "Fix login redirect loop",
        "prompt": "Fix the redirect loop after OAuth callback.",
    }
    model.fallback_reply(ToolCall("CodingAgent", launch_args), when=_asked_launch)
    model.fallback_reply(
        ToolCall(
            "SendToUser",
            lambda body: {
                "content": "Started the coding job on Work MacBook.",
                "coding_jobs": _launch_job_id(body),
                "end_turn": True,
            },
        ),
        when=_after_launch,
    )
    model.fallback_reply(ToolCall("SendToUser", _wake_reply), when=_woke_after_job_end)
    model.fallback_reply(say("Okay.", end_turn=True), when=lambda body: not is_side_call(body))

    computer = StandInComputer(port)
    fixture = CodingJobsFixture(computer, model)
    app = create_app(openai=model.client(), learn_your_voice=False, run_briefs=False)
    verification_routes(app, fixture)

    original_lifespan = app.router.lifespan_context

    @contextlib.asynccontextmanager
    async def lifespan(instance: FastAPI):
        async with original_lifespan(instance):
            computer.start_background()
            try:
                yield
            finally:
                await computer.close()

    app.router.lifespan_context = lifespan
    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    args = parser.parse_args()
    uvicorn.run(app_factory(args.port), host="127.0.0.1", port=args.port, access_log=False)
