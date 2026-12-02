#!/usr/bin/env python3
"""A stand-in for Claude Code as one live session (`claude -p --input-format stream-json
--output-format stream-json --verbose --replay-user-messages --dangerously-skip-permissions
--session-id ID | --resume ID [--append-system-prompt BRIEF] [--model MODEL]`), told stream-json
lines on standard input and writing stream-json lines as Claude Code does: each user message
echoed as it is taken (`isReplay`), then a turn and its `result`.

With no `ANTHROPIC_API_KEY` its turn says it isn't logged in, as Claude Code does. A key holding
"refused" gets Anthropic's 401 on every call: it says it is retrying, again and again, for a
minute, before it gives up. Otherwise each turn commits a file in its working folder with the
message's first line as the commit's subject and ends with a final text saying whether the key
reached it, whether a brief came with `--append-system-prompt`, the session it was given or took
up again, the skills in `CLAUDE_CONFIG_DIR/skills`, whether the repository holds a CLAUDE.md, the
model it was given and how many images the message showed. A message holding SLOW adds a line to
README.md and starts a long command instead: a message told meanwhile steers it (taken at once,
the turn then commits that message's words and says it was steered), and an interrupt stops it
(`error_during_execution`), the session kept. A message holding CRASH starts a long command and
the process dies mid-turn once the file `$HOME/fake-crash` appears, with no result. Sessions are
kept in `CLAUDE_CONFIG_DIR`, as Claude Code keeps its own, so `--resume` of one it never started
fails.
"""

from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, cast

told: queue.Queue[dict[str, Any] | None] = queue.Queue()


def say(event: dict[str, object]) -> None:
    print(json.dumps(event), flush=True)


def read() -> None:
    for line in sys.stdin:
        try:
            told.put(json.loads(line))
        except ValueError:
            continue
    told.put(None)


def main() -> int:
    arguments = sys.argv[1:]
    named = {
        flag: arguments[at + 1]
        for at, flag in enumerate(arguments[:-1])
        if flag in ("--session-id", "--resume", "--append-system-prompt", "--model")
    }
    assert "--replay-user-messages" in arguments and "stream-json" in arguments
    config = Path(os.environ["CLAUDE_CONFIG_DIR"])
    sessions = config / "fake-sessions.json"
    known: list[str] = json.loads(sessions.read_text()) if sessions.is_file() else []
    session = named.get("--resume") or named["--session-id"]
    skills = sorted(path.name for path in (config / "skills").glob("*") if path.is_dir())
    threading.Thread(target=read, daemon=True).start()
    turn = len(known)
    while (line := told.get()) is not None:
        if line.get("type") == "control_request":
            answered(line)
            continue
        echo(line, session)
        if turn == len(known):
            say({"type": "system", "subtype": "init", "session_id": session, "skills": skills})
            if "--resume" in named and session not in known:
                words = f"No conversation found with session ID: {session}"
                say({"type": "result", "is_error": True, "result": words, "session_id": session})
                return 1
            sessions.write_text(json.dumps([*known, session]))
        key = os.environ.get("ANTHROPIC_API_KEY")
        if not key:
            failed("Not logged in · Please run /login", session, None)
            continue
        if "refused" in key:
            retry(session)
            continue
        if "CRASH" in words_of(line):
            crash(session, turn)
        steer = None
        if "SLOW" in words_of(line):
            went, steer = slow(session, turn)
            if went == "interrupted":
                continue
        said = steer or line
        subject = words_of(said).strip().splitlines()[0]
        commit(session, subject, turn)
        final = (
            f"Committed {subject}; key yes; brief {'--append-system-prompt' in named};"
            f" session {session}; resumed {'--resume' in named}; skills {','.join(skills)};"
            f" CLAUDE.md {Path('CLAUDE.md').exists()}; model {named.get('--model')};"
            f" images {images_in(line) + (images_in(steer) if steer else 0)};"
            f" steered {steer is not None};"
            f" temporary folder {os.environ.get('TMPDIR', '')}"
            f" ({'made' if os.path.isdir(os.environ.get('TMPDIR', '')) else 'missing'})."
        )
        assistant(session, f"msg_{turn}b", {"type": "text", "text": final})
        say(
            {
                "type": "result",
                "subtype": "success",
                "is_error": False,
                "result": final,
                "session_id": session,
            }
        )
        turn += 1
    return 0


def slow(session: str, turn: int) -> tuple[str, dict[str, Any] | None]:
    """A long command, until a message told meanwhile steers it or an interrupt stops it."""
    with Path("README.md").open("a") as readme:
        readme.write("Rewriting slowly.\n")
    given = {"command": "sleep 600", "description": "Work slowly"}
    tool: dict[str, object] = {"type": "tool_use", "id": f"toolu_slow{turn}", "name": "Bash"}
    tool["input"] = given
    assistant(session, f"msg_{turn}s", tool)
    deadline = time.monotonic() + 600
    while time.monotonic() < deadline:
        try:
            line = told.get(timeout=0.1)
        except queue.Empty:
            continue
        if line is None:
            sys.exit(0)
        if line.get("type") == "control_request":
            answered(line)
            result = {"type": "tool_result", "tool_use_id": f"toolu_slow{turn}", "is_error": True}
            result["content"] = "The user doesn't want to proceed with this tool use."
            say(
                {
                    "type": "user",
                    "session_id": session,
                    "message": {"role": "user", "content": [result]},
                }
            )
            say(
                {
                    "type": "result",
                    "subtype": "error_during_execution",
                    "is_error": True,
                    "session_id": session,
                }
            )
            return "interrupted", None
        echo(line, session)
        return "steered", line
    return "waited", None


def crash(session: str, turn: int) -> None:
    """A long command, until the process dies mid-turn."""
    given = {"command": "sleep 600", "description": "Work slowly"}
    tool: dict[str, object] = {"type": "tool_use", "id": f"toolu_crash{turn}", "name": "Bash"}
    tool["input"] = given
    assistant(session, f"msg_{turn}c", tool)
    while not (Path(os.environ["HOME"]) / "fake-crash").exists():
        time.sleep(0.05)
    os._exit(1)


def answered(line: dict[str, Any]) -> None:
    response: dict[str, Any] = {"subtype": "success", "request_id": line.get("request_id")}
    response["response"] = {}
    say({"type": "control_response", "response": response})


def echo(line: dict[str, Any], session: str) -> None:
    say({**line, "session_id": session, "isReplay": True})


def blocks(line: dict[str, Any]) -> list[dict[str, Any]]:
    content: Any = line.get("message", {}).get("content")
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    listed = cast(list[object], content or [])
    return [cast(dict[str, Any], b) for b in listed if isinstance(b, dict)]


def words_of(line: dict[str, Any]) -> str:
    return "\n".join(str(b.get("text", "")) for b in blocks(line) if b.get("type") == "text")


def images_in(line: dict[str, Any]) -> int:
    return sum(1 for b in blocks(line) if b.get("type") == "image")


def retry(session: str) -> None:
    """Anthropic's 401 on every call, retried for a minute as Claude Code retries it."""
    for attempt in range(1, 300):
        say(
            {
                "type": "system",
                "subtype": "api_retry",
                "attempt": attempt,
                "error_status": 401,
                "error": "authentication_failed",
                "session_id": session,
            }
        )
        time.sleep(0.2)
    failed("Invalid API key · Fix external API key", session, 401)


def commit(session: str, subject: str, turn: int) -> None:
    """One Bash call that commits a file, and its result."""
    command = f"echo {turn} >> work.txt && git add work.txt && git commit -qm '{subject}'"
    given = {"command": command, "description": "Commit the work"}
    assistant(
        session,
        f"msg_{turn}a",
        {"type": "tool_use", "id": f"toolu_{turn}", "name": "Bash", "input": given},
    )
    ran = subprocess.run(["/bin/sh", "-c", command], capture_output=True, text=True)
    result = {
        "type": "tool_result",
        "tool_use_id": f"toolu_{turn}",
        "is_error": ran.returncode != 0,
        "content": ran.stdout + ran.stderr,
    }
    say({"type": "user", "session_id": session, "message": {"role": "user", "content": [result]}})


def assistant(session: str, message_id: str, block: dict[str, object]) -> None:
    message = {
        "id": message_id,
        "model": "claude-opus-5-5",
        "role": "assistant",
        "content": [block],
    }
    say({"type": "assistant", "session_id": session, "message": message})


def failed(words: str, session: str, status: int | None) -> None:
    say(
        {
            "type": "assistant",
            "session_id": session,
            "error": "authentication_failed",
            "api_error_status": status,
            "message": {
                "id": "synthetic",
                "model": "<synthetic>",
                "role": "assistant",
                "content": [{"type": "text", "text": words}],
            },
        }
    )
    say(
        {
            "type": "result",
            "subtype": "success",
            "is_error": True,
            "result": words,
            "api_error_status": status,
            "session_id": session,
        }
    )


if __name__ == "__main__":
    sys.exit(main())
