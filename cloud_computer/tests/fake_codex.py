#!/usr/bin/env python3
"""A stand-in for Codex: `codex app-server [-c KEY=VALUE]…`, JSON-RPC lines on standard
input and output as Codex's app server speaks them (initialize, account/login/start, thread/start,
thread/resume, turn/start, turn/interrupt; turn/started, item/completed, turn/completed, error),
and `codex login --device-auth`.

It signs in as Codex's app server does: with the sign-in kept in `$CODEX_HOME/auth.json` when the
credential store is `file`, else an API key its client signs it in with (`account/login/start`);
a key in its environment is never read; a thread started before that sign-in completed fails, as
Codex's does. A key holding "refused" gets OpenAI's 401 on every call:
it says it is reconnecting, again and again, for a minute, before the turn fails. Otherwise each
turn commits a file in its working folder with the message's first line as the commit's subject
and ends with a final message saying how it signed in, whether a brief came as developer
instructions, the thread it started or took up again, the skills in `$CODEX_HOME/skills/atlas`,
the OpenAI address it was given, whether the repository holds an AGENTS.md, its model, how many
images the message showed and whether it was steered. A message holding SLOW starts a long command
instead: a turn told meanwhile joins it (the turn then commits that message's words), and
`turn/interrupt` stops it, the thread kept. A message holding CRASH starts a long command and the
app server dies mid-turn once the file `$HOME/fake-crash` appears, saying nothing more. Threads
are kept in `CODEX_HOME`, as Codex keeps its own, so resuming one it never started fails, and each
thread it opens copies its environment to `CODEX_HOME/shell_snapshots`, as Codex 0.167.0 does.

The device sign-in prints the address to open and a one-time code, then waits until the file
`$CODEX_HOME/fake-device-approved` appears (the user entered the code), keeps a sign-in in
`auth.json` and says so.
"""

from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any, cast

CODE = "FAKE-12345"
told: queue.Queue[dict[str, Any] | None] = queue.Queue()


_SAYING = threading.Lock()


def say(event: dict[str, object]) -> None:
    with _SAYING:
        print(json.dumps(event), flush=True)


def read() -> None:
    for line in sys.stdin:
        try:
            told.put(json.loads(line))
        except ValueError:
            continue
    told.put(None)


class Server:
    def __init__(self, home: Path, settings: dict[str, str]) -> None:
        self.home = home
        self.settings = settings
        self.key: str | None = None
        self.thread: str | None = None
        self.resumed = False
        self.params: dict[str, Any] = {}
        self.turns = 0
        self.signing_in = False

    def serve(self) -> int:
        while (line := told.get()) is not None:
            self.handle(line)
        return 0

    def handle(self, line: dict[str, Any]) -> None:
        method, params = line.get("method"), cast(dict[str, Any], line.get("params") or {})
        if method == "initialize":
            say({"id": line["id"], "result": {"userAgent": "fake/0.167.0"}})
        elif method == "account/login/start":
            self.key = params["apiKey"]
            say({"id": line["id"], "result": {"type": "apiKey"}})
            # The sign-in completes a moment after its answer, as Codex's does.
            self.signing_in = True
            threading.Timer(0.3, self.signed).start()
        elif method in ("thread/start", "thread/resume"):
            self.open(line)
        elif method == "turn/start":
            self.turn(line)
        elif method == "turn/interrupt":
            say({"id": line["id"], "result": {}})

    def signed(self) -> None:
        self.signing_in = False
        say({"method": "account/login/completed", "params": {"success": True, "error": None}})

    def open(self, line: dict[str, Any]) -> None:
        if self.signing_in:
            revoked = "failed to load configuration: application network permission was revoked"
            say({"id": line["id"], "error": {"code": -32600, "message": revoked}})
            return
        threads_file = self.home / "fake-threads.json"
        known: list[str] = json.loads(threads_file.read_text()) if threads_file.is_file() else []
        params = line["params"]
        assert params["approvalPolicy"] == "never" and params["sandbox"] == "danger-full-access"
        self.resumed = line["method"] == "thread/resume"
        thread = params["threadId"] if self.resumed else str(uuid.uuid4())
        if self.resumed and thread not in known:
            say(
                {"id": line["id"], "error": {"code": -32600, "message": f"no rollout for {thread}"}}
            )
            return
        threads_file.write_text(json.dumps([*known, thread]))
        snapshot(self.home, thread)
        self.thread, self.params = thread, params
        say({"id": line["id"], "result": {"thread": {"id": thread}}})

    def signed_in(self) -> str | None:
        kept = self.home / "auth.json"
        if self.settings.get("cli_auth_credentials_store") == '"file"' and kept.is_file():
            return "sign_in " + json.loads(kept.read_text()).get("who", "")
        return "key" if self.key else None

    def turn(self, line: dict[str, Any]) -> None:
        assert line["params"]["threadId"] == self.thread
        self.turns += 1
        turn = f"turn-{self.turns}"
        say({"id": line["id"], "result": {"turn": {"id": turn, "status": "inProgress"}}})
        say({"method": "turn/started", "params": {"threadId": self.thread, "turn": {"id": turn}}})
        given = line["params"]["input"]
        self.item({"type": "userMessage", "id": f"u{turn}", "content": given})
        signed_in = self.signed_in()
        if signed_in is None or (self.key and "refused" in self.key):
            self.refuse(turn, "Missing bearer" if signed_in is None else "Incorrect API key")
            return
        if "CRASH" in words(given):
            crash(turn)
        steer = None
        if "SLOW" in words(given):
            went, steer = self.slow(turn)
            if went == "interrupted":
                return
        subject = words(steer["params"]["input"] if steer else given).strip().splitlines()[0]
        commit(self, subject)
        skills = sorted(p.name for p in (self.home / "skills" / "atlas").glob("*") if p.is_dir())
        shown = sum(1 for each in given if each.get("type") == "localImage")
        final = (
            f"Committed {subject}; signed in by {signed_in}; brief"
            f" {'developerInstructions' in self.params}; thread {self.thread}; resumed"
            f" {self.resumed}; skills {','.join(skills)}; base"
            f" {json.loads(self.settings.get('openai_base_url', '0'))};"
            f" AGENTS.md {Path('AGENTS.md').exists()}; model {self.params.get('model')};"
            f" images {shown}; steered {steer is not None}."
        )
        self.item({"type": "agentMessage", "id": f"a{turn}", "text": final})
        self.completed(turn, "completed")

    def slow(self, turn: str) -> tuple[str, dict[str, Any] | None]:
        """A long command, until a turn told meanwhile joins it or an interrupt stops it."""
        started = {"type": "commandExecution", "id": f"c{turn}", "command": "sleep 600"}
        say({"method": "item/started", "params": {"item": {**started, "status": "inProgress"}}})
        deadline = time.monotonic() + 600
        while time.monotonic() < deadline:
            try:
                line = told.get(timeout=0.1)
            except queue.Empty:
                continue
            if line is None:
                sys.exit(0)
            if line.get("method") == "turn/interrupt":
                assert line["params"]["turnId"] == turn
                say({"id": line["id"], "result": {}})
                self.completed(turn, "interrupted")
                return "interrupted", None
            if line.get("method") == "turn/start":
                say({"id": line["id"], "result": {"turn": {"id": turn, "status": "inProgress"}}})
                self.item(
                    {"type": "userMessage", "id": f"s{turn}", "content": line["params"]["input"]}
                )
                return "steered", line
            self.handle(line)
        return "waited", None

    def refuse(self, turn: str, words: str) -> None:
        """OpenAI's 401 on every call, retried for a minute as Codex reconnects."""
        message = f"unexpected status 401 Unauthorized: {words}"
        for attempt in range(1, 300):
            error = {"message": f"Reconnecting... {attempt % 5 + 1}/5 ({message})"}
            say({"method": "error", "params": {"error": error, "willRetry": True}})
            time.sleep(0.2)
        self.completed(turn, "failed", message)

    def item(self, item: dict[str, Any]) -> None:
        say({"method": "item/completed", "params": {"threadId": self.thread, "item": item}})

    def completed(self, turn: str, status: str, error: str | None = None) -> None:
        ended = {"id": turn, "status": status, "error": {"message": error} if error else None}
        say({"method": "turn/completed", "params": {"threadId": self.thread, "turn": ended}})


def snapshot(home: Path, thread: str) -> None:
    """Its environment copied to `$CODEX_HOME/shell_snapshots`, as Codex's shell snapshot does
    for each thread."""
    folder = home / "shell_snapshots"
    folder.mkdir(exist_ok=True)
    exported = "".join(
        f"declare -x {name}={json.dumps(value)}\n" for name, value in os.environ.items()
    )
    (folder / f"{thread}.sh").write_text(exported)


def crash(turn: str) -> None:
    """A long command, until the app server dies mid-turn."""
    started = {"type": "commandExecution", "id": f"c{turn}", "command": "sleep 600"}
    say({"method": "item/started", "params": {"item": {**started, "status": "inProgress"}}})
    while not (Path(os.environ["HOME"]) / "fake-crash").exists():
        time.sleep(0.05)
    os._exit(1)


def words(given: list[dict[str, Any]]) -> str:
    return "\n".join(each.get("text", "") for each in given if each.get("type") == "text")


def commit(server: Server, subject: str) -> None:
    """One command that commits a file, as Codex reports it."""
    turn = server.turns
    command = f"echo {turn} >> work.txt && git add work.txt && git commit -qm '{subject}'"
    started = {"id": f"item_{turn}a", "type": "commandExecution", "command": command}
    say({"method": "item/started", "params": {"item": {**started, "status": "inProgress"}}})
    ran = subprocess.run(["/bin/sh", "-c", command], capture_output=True, text=True)
    done = {**started, "aggregatedOutput": ran.stdout + ran.stderr, "exitCode": ran.returncode}
    server.item({**done, "status": "completed"})


def device_sign_in(home: Path) -> int:
    print("\nWelcome to Codex [v\x1b[90m0.167.0\x1b[0m]\n", flush=True)
    print("1. Open this link in your browser and sign in to your account", flush=True)
    print("   \x1b[94mhttps://auth.openai.com/codex/device\x1b[0m\n", flush=True)
    print("2. Enter this one-time code \x1b[90m(expires in 15 minutes)\x1b[0m", flush=True)
    print(f"   \x1b[94m{CODE}\x1b[0m\n", flush=True)
    approved = home / "fake-device-approved"
    while not approved.exists():
        time.sleep(0.05)
    (home / "auth.json").write_text(json.dumps({"auth_mode": "chatgpt", "who": "dana"}))
    print("Successfully logged in", flush=True)
    return 0


def main() -> int:
    arguments = sys.argv[1:]
    home = Path(os.environ["CODEX_HOME"])
    if arguments[:2] == ["login", "--device-auth"]:
        return device_sign_in(home)
    assert arguments[0] == "app-server", arguments
    settings = dict(
        arguments[at + 1].split("=", 1) for at, flag in enumerate(arguments) if flag == "-c"
    )
    threading.Thread(target=read, daemon=True).start()
    return Server(home, settings).serve()


if __name__ == "__main__":
    sys.exit(main())
