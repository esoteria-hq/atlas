#!/usr/bin/env python3
"""A stand-in for OpenCode 2's server (`opencode serve --hostname H --port P`), answering the
`/api` routes a coding job drives as OpenCode 2 answers them, behind its basic auth
(`OPENCODE_SERVER_PASSWORD`, user `opencode`), with its event stream (`/api/event`).

A session takes prompts into its inbox: one told an idle session starts an execution at once;
while one runs, a `steer` is delivered at its next step and a `queue` after its current reply, as
OpenCode delivers them; `interrupt` ends the execution `interrupted`. Each message delivered
commits a file in the session's directory with the message's first line as the commit's subject,
and the reply names the relay its config (`OPENCODE_CONFIG_CONTENT`) points at, whether the job's
token reached it (`CODING_JOB_TOKEN`), the session's agent and that agent's system text, the
skills folders its config lists and each file the message carried (`file <name> <uri>`, the file
found at its file:// URI). A line `SHOT <name>` has it save a screenshot as
`atlas-artifacts/<name>` and name it. A message holding SLOW keeps working step by step until a
steer or an interrupt reaches it; one holding FAIL ends the execution failed, as a model that
can't be reached does. A brief holding NO-START has the server exit at once, naming its own
routes, as an OpenCode that can't start does. A body with a field OpenCode refuses is answered
400. Sessions are kept where OpenCode keeps its own data (`XDG_DATA_HOME`, else the home
folder's), so a server started again carries one on. The desktop's tests run it as Atlas's coding
agent on a Mac too.
"""

from __future__ import annotations

import base64
import json
import os
import queue
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlsplit

DATA = os.environ.get("XDG_DATA_HOME") or os.path.join(os.environ["HOME"], ".local", "share")
KEPT = os.path.join(DATA, "fake-opencode", "sessions.json")
SESSIONS: dict[str, dict[str, Any]] = (
    json.load(open(KEPT)) if os.path.isfile(KEPT) else {}  # noqa: SIM115 - read once at start
)
for _each in SESSIONS.values():
    _each.update(running=False, interrupted=False, inbox=[])
LOCK = threading.Lock()
LISTENERS: list[queue.Queue[dict[str, Any]]] = []
SHOT = bytes.fromhex("89504e470d0a1a0a") + b"shot"
CONFIG = json.loads(os.environ.get("OPENCODE_CONFIG_CONTENT") or "{}")
PASSWORD = os.environ.get("OPENCODE_SERVER_PASSWORD", "")
# The fields OpenCode's routes take; any other is refused (`additionalProperties: false`).
SESSION_FIELDS = {
    "id",
    "parentID",
    "title",
    "agent",
    "model",
    "location",
    "metadata",
    "permissions",
}
PROMPT_FIELDS = {"id", "text", "files", "agents", "skills", "metadata", "delivery", "resume"}
_STEP = 0.05


def _keep() -> None:
    """Save the sessions; called holding LOCK."""
    os.makedirs(os.path.dirname(KEPT), exist_ok=True)
    kept = {
        key: {k: v for k, v in each.items() if k not in ("running", "interrupted", "inbox")}
        for key, each in SESSIONS.items()
    }
    with open(KEPT, "w") as out:
        json.dump(kept, out)


def _publish(kind: str, session: str, **data: Any) -> None:
    event = {"id": f"evt_{time.time_ns()}", "type": kind, "data": {"sessionID": session, **data}}
    for listener in list(LISTENERS):
        listener.put(event)


def _said(session: dict[str, Any], message: dict[str, Any]) -> None:
    """Add a message to the session's own; called holding LOCK."""
    session["messages"].append({"id": f"msg_{time.time_ns()}", **message})
    _keep()


def _deliver(key: str, session: dict[str, Any], item: dict[str, Any]) -> None:
    """Add an inbox item to the session's messages; called holding LOCK."""
    session["inbox"].remove(item)
    _said(session, {"type": "user", "text": item["text"], "files": item.get("files", [])})
    _publish("session.inbox.delivered", key, inboxID=item["id"])


def _steered(key: str, session: dict[str, Any]) -> dict[str, Any] | None:
    with LOCK:
        steer = next((each for each in session["inbox"] if each["delivery"] == "steer"), None)
        if steer is not None:
            _deliver(key, session, steer)
        return steer


def _execute(key: str) -> None:
    session = SESSIONS[key]
    _publish("session.execution.started", key)
    while True:
        with LOCK:
            if not session["inbox"]:
                _idle(session, "succeeded")
                break
            item = session["inbox"][0]
            _deliver(key, session, item)
        text = item["text"]
        while "SLOW" in text and not session["interrupted"]:
            time.sleep(_STEP)
            if (steer := _steered(key, session)) is not None:
                text = steer["text"]
        time.sleep(_STEP)
        if session["interrupted"]:
            with LOCK:
                _idle(session, "interrupted")
            break
        if "FAIL" in text:
            with LOCK:
                unreachable = {"type": "provider.transport", "message": "ECONNREFUSED: no model."}
                _idle(session, "failed", unreachable)
            break
        _reply(key, session, text, item.get("files", []))
    _publish(f"session.execution.{session['outcome']}", key)


def _idle(session: dict[str, Any], outcome: str, error: dict[str, str] | None = None) -> None:
    """End the session's execution; called holding LOCK."""
    _said(session, {"type": "idle", "outcome": outcome, **({"error": error} if error else {})})
    session.update(running=False, interrupted=False, outcome=outcome)
    _keep()


def _reply(key: str, session: dict[str, Any], text: str, files: list[dict[str, Any]]) -> None:
    subject = text.splitlines()[0]
    name = f"change-{len(session['messages'])}.txt"
    command = (
        f"cd {session['directory']} && echo done > {name} && git add {name}"
        f" && git commit -qm '{subject}'"
    )
    ran = subprocess.run(
        ["/bin/sh", "-c", command],
        cwd=session["directory"],
        capture_output=True,
        text=True,
        env={
            **os.environ,
            "GIT_AUTHOR_NAME": "Atlas",
            "GIT_AUTHOR_EMAIL": "atlas@example.com",
            "GIT_COMMITTER_NAME": "Atlas",
            "GIT_COMMITTER_EMAIL": "atlas@example.com",
        },
    )
    _publish("session.step.ended", key, finish="tool-calls", files=[name])
    token = "yes" if os.environ.get("CODING_JOB_TOKEN") else "no"
    agent = CONFIG.get("agents", {}).get(session["agent"], {})
    said = (
        f"Committed {name}. Relay {_relay()}; token {token}; agent {session['agent']};"
        f" skills {', '.join(CONFIG.get('skills', []))}; told {agent.get('system', '')!r};"
        f" temporary folder {os.environ.get('TMPDIR', '')}"
        f" ({'made' if os.path.isdir(os.environ.get('TMPDIR', '')) else 'missing'})."
    )
    for each in files:
        uri = str(each["uri"])
        if os.path.isfile(uri.removeprefix("file://")):
            said += f" file {each.get('name')} {uri}."
    for line in text.splitlines():
        if line.startswith("SHOT "):
            shot = os.path.join(session["directory"], "atlas-artifacts", line[5:].strip())
            os.makedirs(os.path.dirname(shot), exist_ok=True)
            with open(shot, "wb") as out:
                out.write(SHOT)
            said += f" Saved atlas-artifacts/{os.path.basename(shot)}."
    tool = {
        "type": "tool",
        "id": f"call_{time.time_ns()}",
        "name": "shell",
        "state": {
            "status": "completed",
            "input": {"command": command, "description": "Commit the change"},
            "content": [{"type": "text", "text": ran.stdout + ran.stderr}],
        },
    }
    with LOCK:
        _said(
            session,
            {
                "type": "assistant",
                "agent": session["agent"],
                "content": [tool, {"type": "text", "text": said}],
                "finish": "stop",
            },
        )
    _publish("session.step.ended", key, finish="stop", files=[])


def _relay() -> str:
    providers: dict[str, Any] = CONFIG.get("providers", {})
    provider: dict[str, Any] = next(iter(providers.values()), dict[str, Any]())
    return str(provider.get("settings", {}).get("baseURL"))


class Server(ThreadingHTTPServer):
    daemon_threads = True


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: object) -> None:
        pass

    def _allowed(self) -> bool:
        wanted = "Basic " + base64.b64encode(f"opencode:{PASSWORD}".encode()).decode()
        if not PASSWORD or self.headers.get("authorization") == wanted:
            return True
        self._answer(401, {"error": "unauthorized"})
        return False

    def _answer(self, status: int, body: object | None) -> None:
        data = b"" if body is None else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        if not self._allowed():
            return
        address = urlsplit(self.path)
        asked = {key: values[0] for key, values in parse_qs(address.query).items()}
        parts = address.path.strip("/").split("/")
        if parts == ["api", "event"]:
            return self._events()
        if parts == ["api", "session", "active"]:
            with LOCK:
                running = {
                    k: {"type": "running"} for k, each in SESSIONS.items() if each["running"]
                }
            return self._answer(200, {"data": running})
        session = (
            SESSIONS.get(parts[2]) if len(parts) >= 3 and parts[:2] == ["api", "session"] else None
        )
        if session is None:
            return self._answer(404, {"error": "not found"})
        if len(parts) == 3:
            outcome = session.get("outcome")
            return self._answer(
                200, {"data": {"id": parts[2], "agent": session["agent"], "outcome": outcome}}
            )
        if parts[3] == "inbox":
            with LOCK:
                return self._answer(200, {"data": list(session["inbox"])})
        if parts[3] == "message":
            return self._messages(session, asked)
        self._answer(404, {"error": "not found"})

    def _messages(self, session: dict[str, Any], asked: dict[str, str]) -> None:
        """A page of the session's messages, oldest first: `limit` from the place `cursor` names.
        The first page names its order and a later one only its cursor, as OpenCode requires."""
        if "cursor" in asked and "order" in asked:
            return self._answer(400, {"_tag": "InvalidCursorError"})
        assert "cursor" in asked or asked.get("order") == "asc", asked
        start, limit = int(asked.get("cursor") or 0), int(asked.get("limit") or 50)
        with LOCK:
            page = session["messages"][start : start + limit]
        self._answer(200, {"data": page, "cursor": {"next": str(start + len(page))}})

    def _events(self) -> None:
        listener: queue.Queue[dict[str, Any]] = queue.Queue()
        LISTENERS.append(listener)
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.send_header("cache-control", "no-cache")
        self.end_headers()
        try:
            self.wfile.write(b'data: {"type":"server.connected","data":{}}\n\n')
            self.wfile.flush()
            while True:
                try:
                    event = listener.get(timeout=0.5)
                except queue.Empty:
                    continue
                self.wfile.write(f"data: {json.dumps(event)}\n\n".encode())
                self.wfile.flush()
        except OSError:
            pass
        finally:
            LISTENERS.remove(listener)

    def do_POST(self) -> None:
        if not self._allowed():
            return
        length = int(self.headers.get("content-length") or 0)
        body = json.loads(self.rfile.read(length) or b"{}")
        parts = urlsplit(self.path).path.strip("/").split("/")
        if parts == ["api", "session"]:
            if set(body) - SESSION_FIELDS:
                return self._answer(400, {"error": f"unknown fields {set(body) - SESSION_FIELDS}"})
            key = f"ses_{len(SESSIONS) + 1}"
            directory = body["location"]["directory"]
            with LOCK:
                SESSIONS[key] = {
                    "directory": directory,
                    "agent": body.get("agent") or "build",
                    "messages": [],
                    "running": False,
                    "interrupted": False,
                    "inbox": [],
                }
                _keep()
            return self._answer(200, {"data": {"id": key, "agent": SESSIONS[key]["agent"]}})
        session = SESSIONS.get(parts[2]) if len(parts) == 4 else None
        if session is None:
            return self._answer(404, {"error": "no such session"})
        if parts[3] == "prompt":
            return self._prompt(parts[2], session, body)
        if parts[3] == "interrupt":
            return self._interrupt(session)
        self._answer(404, {"error": "not found"})

    def _prompt(self, key: str, session: dict[str, Any], body: dict[str, Any]) -> None:
        if set(body) - PROMPT_FIELDS:
            return self._answer(400, {"error": f"unknown fields {set(body) - PROMPT_FIELDS}"})
        item = {
            "id": f"msg_{time.time_ns()}",
            "sessionID": key,
            "type": "user",
            "text": body["text"],
            "files": body.get("files", []),
            "delivery": body.get("delivery") or "steer",
        }
        with LOCK:
            session["inbox"].append(item)
            idle = not session["running"]
            session["running"] = True
        _publish("session.inbox.enqueued", key, inboxID=item["id"])
        if idle:
            threading.Thread(target=_execute, args=(key,), daemon=True).start()
        self._answer(200, {"data": item})

    def _interrupt(self, session: dict[str, Any]) -> None:
        running = session["running"]
        session["interrupted"] = running
        deadline = time.monotonic() + 5
        while session["running"] and time.monotonic() < deadline:
            time.sleep(0.01)
        self._answer(200, {"interrupted": running})


def main() -> None:
    arguments = sys.argv[1:]
    assert arguments[0] == "serve", arguments
    host = arguments[arguments.index("--hostname") + 1]
    port = int(arguments[arguments.index("--port") + 1])
    # The desktop's tests read what each start was given.
    if noted := os.environ.get("FAKE_AGENT_TOKEN"):
        with open(noted, "a") as out:
            out.write(os.environ.get("CODING_JOB_TOKEN", "") + "\n")
    if noted := os.environ.get("FAKE_OPENCODE_PID"):
        with open(noted, "w") as out:
            out.write(str(os.getpid()))
    if noted := os.environ.get("FAKE_OPENCODE_CONFIG"):
        with open(noted, "w") as out:
            out.write(os.environ.get("OPENCODE_CONFIG_CONTENT", ""))
    if "NO-START" in json.dumps(CONFIG.get("agents", {})):
        print("opencode: failed to listen on /api/session: EADDRINUSE", file=sys.stderr)
        sys.exit(1)
    server = Server((host, port), Handler)
    print(f"server listening on http://{host}:{port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
