"""The user's Claude Code as a coding job runs it: installed on first use in the home folder at the
version `claude_code/package-lock.json` pins (each package checked against the lockfile's
checksum; Claude Code is Anthropic's proprietary program, so no image carries it), run as one live
session per job (`claude -p --input-format stream-json --output-format stream-json`, the job's
brief through `--append-system-prompt`, never a CLAUDE.md in the user's repository), and its
output read back as the job's receipt and transcript (.scratch/coding-agents/issues/01-…,
`## Answer`; 08; 23).

Its standard input takes the user's messages as stream-json lines, images as image blocks: one
told while a turn works reaches that turn at its next step (Claude Code's own steering: "The user
sent a new message while you were working"), and one told while it is idle starts a turn. A
`control_request` of subtype `interrupt` stops the running turn and keeps the session
(`error_during_execution`). It echoes each message as it takes it (`--replay-user-messages`), so
the job knows when every message it was told has been taken, and the transcript shows each where
it landed. In headless mode it has no tool to ask the user; a question comes back in its words.

It runs as a terminal command of the job's task, in the task's sandbox as the terminal's own
user, with the user's Claude API key from their command secrets (`KEY_VARIABLE`), so its model
calls go to Anthropic under the user's key, never through the engine's model relay. Its own
settings and sessions live in an Atlas folder (`CLAUDE_CONFIG_DIR`), where the coding skills are
put as its user skills, so none of the user's own settings load; the repository's CLAUDE.md and
skills do. It never updates itself.
"""

import base64
import json
import re
import shlex
import uuid
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any, ClassVar, cast

from cloud_computer import cli_logins
from cloud_computer.opencode import RELEASE
from cloud_computer.own_agents import (
    NOT_INSTALLED,
    Install,
    Line,
    Outcome,
    Shown,
    Trouble,
    inbox_reader,
    install_or_mark,
)
from cloud_computer.own_agents import installed as installed_in

# The lockfile the release carries (`claude_code/`), installed from only when a user picks it.
PACKAGE = RELEASE / "claude_code"
KEY_VARIABLE = "ANTHROPIC_API_KEY"
# An Anthropic-compatible address the user saved among their secrets, which Claude Code reads.
BASE_URL_VARIABLE = "ANTHROPIC_BASE_URL"
# Where it is installed and keeps its own settings and sessions, in the home folder: one of the
# folders of the logins a coding job's commands see.
HOME_FOLDER = cli_logins.CLAUDE_CODE_FOLDER
# What a model call Anthropic answered 401 to looks like: the key was refused.
_REFUSED = 401
_SYNTHETIC = "<synthetic>"
# The instruction files Claude Code loads from a folder, and the characters a glob reads as more
# than themselves.
_INSTRUCTIONS = ("CLAUDE.md", "CLAUDE.local.md", ".claude/CLAUDE.md", ".claude/rules/**")
_GLOB = re.compile(r"[\\*?\[\](){}!+@]")
# How a turn its interrupt stopped ends.
_INTERRUPTED = "error_during_execution"


@dataclass(frozen=True)
class ClaudeCode:
    """The user's Claude Code as a coding job runs it (`own_agents.Program`), installed as
    `install` says."""

    install: Install = field(default_factory=lambda: Install(PACKAGE))
    agent: ClassVar[str] = "claude_code"
    name: ClassVar[str] = "Claude Code"
    key: ClassVar[str] = KEY_VARIABLE
    needs_key: ClassVar[bool] = True
    secrets: ClassVar[tuple[str, ...]] = (KEY_VARIABLE, BASE_URL_VARIABLE)

    def new_session(self) -> str:
        return str(uuid.uuid4())

    def command(
        self,
        *,
        directory: str,
        inbox: str,
        output: str,
        log: str,
        session: str | None,
        resume: bool,
        brief: str,
        model: str | None = None,
    ) -> str:
        assert session is not None, "Claude Code's sessions are named before their first turn"
        pinned = installed_in(HOME_FOLDER, self.install.version)
        config = f'"$HOME/{HOME_FOLDER}/config"'
        setup = install_or_mark(self.install, pinned, "claude", output=output, log=log)
        skills = (
            f"rm -rf {config}/skills && mkdir -p {config}"
            f" && {{ cp -R {shlex.quote(str(self.install.skills))} {config}/skills || true; }}"
        )
        run = (
            f"CLAUDE_CONFIG_DIR={config} IS_SANDBOX=1 DISABLE_AUTOUPDATER=1 DISABLE_TELEMETRY=1"
            f' CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1 exec "{pinned}/node_modules/.bin/claude" '
            + " ".join(shlex.quote(flag) for flag in flags(session, resume, brief, model))
            + " --settings "
            + shlex.quote(json.dumps({"claudeMdExcludes": outside_the_repository(directory)}))
            + f' < <({inbox_reader(inbox)}) >>"{output}" 2>>"{log}"'
        )
        return f"{setup}; {skills}; cd {shlex.quote(directory)} && {run}"

    def opening(
        self,
        said: list[Line],
        *,
        directory: str,
        session: str | None,
        resume: bool,
        brief: str,
        model: str | None,
    ) -> list[Line]:
        return []

    def tell(self, said: list[Line], number: int, text: str, shown: list[Shown]) -> list[Line]:
        return [told(text, shown)]

    def interrupt(self, said: list[Line], number: int) -> list[Line]:
        return [interrupt(number)]

    def answers(self, said: list[Line], answered: set[str]) -> list[tuple[str, Line]]:
        return []

    def idle(self, said: list[Line], told: int) -> bool:
        return idle(said, told)

    def session(self, said: list[Line]) -> str | None:
        return next((e.get("session_id") for e in said if e.get("session_id")), None)

    def outcome(self, said: list[Line], *, stopped: bool) -> Outcome:
        return outcome(said, stopped=stopped, version=self.install.version)

    def refused(self, said: list[Line]) -> Trouble | None:
        return "bad_key" if key_refused(said) else None

    def messages(self, said: list[Line]) -> list[dict[str, Any]]:
        return messages(said)


def flags(session: str, resume: bool, brief: str, model: str | None) -> list[str]:
    """Claude Code's flags for a job's live session, the same on the cloud computer and the Mac
    (`desktop/src/main/coding-jobs/programs.ts`)."""
    named = [
        "-p",
        "--input-format",
        "stream-json",
        "--output-format",
        "stream-json",
        "--verbose",
        "--replay-user-messages",
        "--dangerously-skip-permissions",
        "--resume" if resume else "--session-id",
        session,
    ]
    if brief:
        named += ["--append-system-prompt", brief]
    if model:
        named += ["--model", model]
    return named


def outside_the_repository(directory: str) -> list[str]:
    """The CLAUDE.md files of every folder above the job's repository, which Claude Code would
    load as project instructions (the home folder's `.claude/CLAUDE.md` among them, the user's own
    on the cloud computer), as `claudeMdExcludes` globs: only the repository's own load."""
    excluded: list[str] = []
    for folder in PurePosixPath(directory).parents:
        base = _GLOB.sub(r"\\\g<0>", str(folder).rstrip("/"))
        excluded += [f"{base}/{name}" for name in _INSTRUCTIONS]
    return excluded


def told(text: str, shown: list[Shown]) -> Line:
    """A user message: its images as image blocks, then its words."""
    images: list[dict[str, Any]] = [
        {
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": each.media_type,
                "data": base64.b64encode(each.data).decode(),
            },
        }
        for each in shown
    ]
    content = [*images, {"type": "text", "text": text}]
    return {
        "type": "user",
        "message": {"role": "user", "content": content},
        "parent_tool_use_id": None,
    }


def interrupt(number: int) -> Line:
    return {
        "type": "control_request",
        "request_id": f"interrupt-{number}",
        "request": {"subtype": "interrupt"},
    }


def idle(said: list[Line], told: int) -> bool:
    """Whether Claude Code took each of the `told` messages (its echo of each) and ended the turn
    the last one went into: a result after the last echo."""
    last_echo = -1
    echoes = 0
    last_result = -1
    for at, event in enumerate(said):
        if _echo(event):
            echoes += 1
            last_echo = at
        elif event.get("type") == "result":
            last_result = at
    return echoes >= told and (told == 0 or last_result > last_echo)


def key_refused(said: list[Line]) -> bool:
    """Whether Anthropic refused the key: Claude Code retries a 401 for minutes before it ends,
    so its first retry says so."""
    return any(
        (event.get("type") == "system" and event.get("error_status") == _REFUSED)
        or (event.get("type") == "assistant" and event.get("api_error_status") == _REFUSED)
        for event in said
    )


def outcome(said: list[Line], *, stopped: bool, version: str = "") -> Outcome:
    """How its last turn went, from what the process said: its last result line, or, with none,
    a refused key, an install that failed, its command stopped, or a crash. A turn an interrupt
    ended is stopped."""
    session = next((e.get("session_id") for e in said if e.get("session_id")), None)
    result = next((e for e in reversed(said) if e.get("type") == "result"), None)
    if NOT_INSTALLED in said:
        named = f"Claude Code {version}".strip()
        return Outcome("failed", f"{named} couldn't be installed.", "not_installed")
    if result is None:
        if key_refused(said):
            return Outcome("failed", "Anthropic refused the Claude API key.", "bad_key", session)
        if stopped:
            return Outcome("stopped", session=session)
        return Outcome("failed", "Claude Code stopped without saying how it ended.", None, session)
    if not result.get("is_error"):
        return Outcome("done", session=session)
    if result.get("subtype") == _INTERRUPTED:
        return Outcome("stopped", session=session)
    text = str(result.get("result") or result.get("subtype") or "Claude Code failed.")
    if "/login" in text or "Not logged in" in text:
        return Outcome("failed", text, "not_signed_in", session)
    if key_refused(said) or result.get("api_error_status") == _REFUSED or "API key" in text:
        return Outcome("failed", text, "bad_key", session)
    return Outcome("failed", text, None, session)


def _echo(event: Line) -> bool:
    return event.get("type") == "user" and event.get("isReplay") is True


@dataclass
class _Messages:
    """Claude Code's events as the coding job's transcript keeps messages (OpenCode's shape:
    `info.role`, and parts of text, reasoning and tools), so one transcript serves both."""

    said: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])
    tools: dict[str, dict[str, Any]] = field(default_factory=dict[str, dict[str, Any]])
    last_id: str | None = None

    def event(self, event: Line) -> None:
        kind = event.get("type")
        if _echo(event):
            self._user(cast(dict[str, Any], event.get("message") or {}))
        elif kind == "assistant":
            self._assistant(cast(dict[str, Any], event.get("message") or {}))
        elif kind == "user":
            self._results(cast(dict[str, Any], event.get("message") or {}))
        elif kind == "result" and event.get("subtype") != _INTERRUPTED:
            self._result(event)

    def _user(self, message: dict[str, Any]) -> None:
        content = message.get("content")
        if isinstance(content, str):
            text = content
        else:
            text = "\n".join(
                str(block.get("text", ""))
                for block in _blocks(message)
                if block.get("type") == "text"
            )
        self.said.append({"info": {"role": "user"}, "parts": [{"type": "text", "text": text}]})
        self.last_id = None

    def _assistant(self, message: dict[str, Any]) -> None:
        if message.get("model") == _SYNTHETIC:
            return
        parts = [part for block in _blocks(message) if (part := self._part(block)) is not None]
        if message.get("id") is not None and message.get("id") == self.last_id:
            self.said[-1]["parts"].extend(parts)
            return
        self.said.append({"info": {"role": "assistant"}, "parts": parts})
        self.last_id = message.get("id")

    def _part(self, block: dict[str, Any]) -> dict[str, Any] | None:
        match block.get("type"):
            case "text":
                return {"type": "text", "text": str(block.get("text", ""))}
            case "thinking":
                return {"type": "reasoning", "text": str(block.get("thinking", ""))}
            case "tool_use":
                given = cast(dict[str, Any], block.get("input") or {})
                part: dict[str, Any] = {
                    "type": "tool",
                    "tool": str(block.get("name", "")),
                    "state": {"status": "running", "title": _title(given), "input": given},
                }
                self.tools[str(block.get("id"))] = part
                return part
            case _:
                return None

    def _results(self, message: dict[str, Any]) -> None:
        for block in _blocks(message):
            part = self.tools.get(str(block.get("tool_use_id")))
            if block.get("type") != "tool_result" or part is None:
                continue
            content = block.get("content")
            if isinstance(content, list):
                content = "\n".join(
                    str(cast(dict[str, Any], each).get("text", ""))
                    for each in cast(list[Any], content)
                    if isinstance(each, dict)
                )
            state = part["state"]
            state["status"] = "error" if block.get("is_error") else "completed"
            state["output"] = str(content or "")

    def _result(self, event: Line) -> None:
        text = str(event.get("result") or "")
        if event.get("is_error"):
            error = {"name": "ClaudeCodeError", "data": {"message": text or event.get("subtype")}}
            self.said.append({"info": {"role": "assistant", "error": error}, "parts": []})
        elif text and _final_text(self.said) != text:
            self.said.append(
                {"info": {"role": "assistant"}, "parts": [{"type": "text", "text": text}]}
            )
        self.last_id = None


def messages(said: list[Line]) -> list[dict[str, Any]]:
    """The job's messages, oldest first: each message it was told where it took it, and what
    Claude Code said and did."""
    kept = _Messages()
    for event in said:
        kept.event(event)
    return kept.said


def _blocks(message: dict[str, Any]) -> list[dict[str, Any]]:
    content = message.get("content")
    if not isinstance(content, list):
        return []
    return [block for block in cast(list[Any], content) if isinstance(block, dict)]


def _title(given: dict[str, Any]) -> str:
    for key in ("description", "command", "file_path", "pattern", "url"):
        if given.get(key):
            return str(given[key])[:500]
    return ""


def _final_text(said: list[dict[str, Any]]) -> str | None:
    if not said or said[-1]["info"].get("role") != "assistant":
        return None
    texts = [str(p.get("text", "")) for p in said[-1]["parts"] if p.get("type") == "text"]
    return "\n".join(texts).strip() or None
