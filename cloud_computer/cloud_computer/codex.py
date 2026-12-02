"""The user's Codex as a coding job runs it: installed on first use in the home folder at the
version `codex/package-lock.json` pins (each package checked against the lockfile's checksum; no
image carries it, as it is about 412 MB that most users never run), run as one live session per
job (`codex app-server`, JSON-RPC lines on its standard input and output: a thread with the job's
brief as its developer instructions, never an AGENTS.md written into the user's repository, and a
turn for each message), and its output read back as the job's receipt and transcript
(.scratch/coding-agents/issues/01-…, `## Answer`; 09; 23).

A message told while it is idle starts a turn (`turn/start`); one told while a turn works joins
that turn at its next step, as `turn/start` does on an active turn (`turn/steer` does the same,
but refuses once the turn has ended, which a steer arriving late would lose). `turn/interrupt`
stops the running turn and keeps the thread. Images go as `localImage` items, read by Codex from
the repository's `uploads/`. A follow-up after the job ended takes the thread up again
(`thread/resume`).

Codex keeps its own state, the user's sign-in among it, in `CODEX_HOME`, a folder in the home
folder's `.local`, which is one of the folders the cloud computer keeps with the user's
command-line logins (`cli_logins.HOME_FOLDERS`), the part of them a coding job's commands see
(`cli_logins.CODING_JOB_FOLDERS`; no other login of the user's): the user signs in there once,
with the device sign-in `sign_in_command` starts (a link and a one-time code they open on any
device), and every later job finds it. The service never reads it. A user with no sign-in may
give an OpenAI API key instead, one of their command secrets (`KEY_VARIABLE`): the command signs
the app server in with it in memory alone (`account/login/start` with the credential store
`ephemeral`; the server reads no key from its environment), the line built from the variable by
the command itself, which then leaves the variable out of Codex's environment (Codex copies its
environment to `CODEX_HOME/shell_snapshots`), so the key is never written to a file; a kept
sign-in is preferred over it.
Either way its model calls go to OpenAI, never through the engine's model relay. The coding
skills are put in `CODEX_HOME/skills/atlas`, its user skills; none of the user's own settings
load, and the repository's AGENTS.md does.

Each thread runs with approvals `never` and the sandbox `danger-full-access`: Codex's own sandbox
(bubblewrap) can't make its namespaces inside the task's sandbox, and where it can it leaves
`.git` read-only, so a job couldn't commit. The task's sandbox the command runs in is the guard,
as for Claude Code. Anything Codex still asks of its client is refused, so it carries on and puts
a question for the user in its last words.
"""

import json
import re
import shlex
from dataclasses import dataclass, field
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

# The lockfile the release carries (`codex/`), installed from only when a user picks Codex.
PACKAGE = RELEASE / "codex"
KEY_VARIABLE = "OPENAI_API_KEY"
# An OpenAI-compatible address the user saved among their secrets, which Codex is pointed at.
BASE_URL_VARIABLE = "OPENAI_BASE_URL"
# Where it is installed, in the home folder: one of the folders of the logins a coding job's
# commands see.
HOME_FOLDER = cli_logins.CODEX_FOLDER
# Codex's own state and the user's sign-in: kept with the command-line logins.
CODEX_HOME = f"$HOME/{HOME_FOLDER}/home"
# The lines a command writes before Codex's own: no sign-in and no key, or which it uses.
NOT_SIGNED_IN = {"type": "atlas", "subtype": "not_signed_in"}
_SIGNED_IN = "signed_in"
# What a call OpenAI refused looks like in Codex's errors: the key or sign-in was refused.
_REFUSED = "401 Unauthorized"
# The words the device sign-in prints when there is nothing to do, or it couldn't install Codex.
ALREADY_SIGNED_IN = "Codex is already signed in on the cloud computer."
_ANSI = re.compile(r"\x1b\[[0-9;]*m")
# The ids of the requests the job sends: the thread's, its sign-in by key, each turn's.
_THREAD = "thread"
_LOGIN = "login"
_TURN = "turn-"
# What Codex is told when it asks its client anything: the job runs it without asking.
_NOT_ASKED = (
    "Atlas runs you without asking: decide yourself, or end your turn with your question for the"
    " user in your last message."
)
# Every thread's settings: no approvals asked, Codex's own sandbox off (the task's is the guard).
_UNASKED = {"approvalPolicy": "never", "sandbox": "danger-full-access"}
# The handshake the app server takes before any request.
_HANDSHAKE = (
    {
        "id": "initialize",
        "method": "initialize",
        "params": {
            "clientInfo": {"name": "atlas", "title": "Atlas", "version": "1"},
            "capabilities": None,
        },
    },
    {"method": "initialized"},
)


@dataclass(frozen=True)
class Codex:
    """The user's Codex as a coding job runs it (`own_agents.Program`), installed as `install`
    says."""

    install: Install = field(default_factory=lambda: Install(PACKAGE))
    agent: ClassVar[str] = "codex"
    name: ClassVar[str] = "Codex"
    key: ClassVar[str] = KEY_VARIABLE
    needs_key: ClassVar[bool] = False
    secrets: ClassVar[tuple[str, ...]] = (KEY_VARIABLE, BASE_URL_VARIABLE)

    def new_session(self) -> None:
        """Codex names its thread itself, answering the thread's start."""
        return None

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
        codex = f'"{self.installed()}/node_modules/.bin/codex"'
        signed_in = shlex.quote(
            json.dumps({"type": "atlas", "subtype": _SIGNED_IN, "by": "sign_in"})
        )
        by_key = shlex.quote(json.dumps({"type": "atlas", "subtype": _SIGNED_IN, "by": "key"}))
        no_one = shlex.quote(json.dumps(NOT_SIGNED_IN))
        # The key is read into a variable of the shell's alone and left out of Codex's
        # environment, which Codex copies to disk (`$CODEX_HOME/shell_snapshots`).
        signing_in = (
            f'k="${{{KEY_VARIABLE}:-}}"; unset CODEX_API_KEY {KEY_VARIABLE};'
            f' if [ -s "$CODEX_HOME/auth.json" ]; then echo {signed_in}'
            f' >>"{output}"; store=file; login=; elif [ -n "$k" ]; then'
            f' echo {by_key} >>"{output}"; store=ephemeral; login=1; else'
            f' echo {no_one} >>"{output}"; exit 4; fi'
        )
        handshake = " ".join(shlex.quote(json.dumps(line)) for line in _HANDSHAKE)
        told = (
            f"printf '%s\\n' {handshake}; if [ -n \"$login\" ]; then {_login_line()}; fi;"
            f" {inbox_reader(inbox)}"
        )
        run = (
            f'set -- -c "cli_auth_credentials_store=\\"$store\\"";'
            f' if [ -n "${{{BASE_URL_VARIABLE}:-}}" ]; then set -- "$@" -c'
            f' "openai_base_url=\\"${BASE_URL_VARIABLE}\\""; fi;'
            f' exec {codex} app-server "$@" < <({told}) >>"{output}" 2>>"{log}"'
        )
        return (
            f"{install_or_mark(self.install, self.installed(), 'codex', output=output, log=log)}; "
            f"{_home(self.install)}; {signing_in}; cd {shlex.quote(directory)} && {run}"
        )

    def opening(
        self,
        said: list[Line],
        *,
        directory: str,
        session: str | None,
        resume: bool,
        brief: str,
        model: str | None,
    ) -> list[Line] | None:
        """The thread's start, once the command has said how Codex signs in and, by key, that
        sign-in has completed: a thread started while the app server is still signing in fails
        ("application network permission was revoked")."""
        if not any(e.get("subtype") == _SIGNED_IN for e in said):
            return None
        if _by_key(said) and not any(e.get("method") == "account/login/completed" for e in said):
            return None
        params: dict[str, Any] = {"cwd": directory, **_UNASKED}
        if brief:
            params["developerInstructions"] = brief
        if model:
            params["model"] = model
        if resume and session:
            return [
                {
                    "id": _THREAD,
                    "method": "thread/resume",
                    "params": {**params, "threadId": session},
                }
            ]
        return [{"id": _THREAD, "method": "thread/start", "params": params}]

    def tell(
        self, said: list[Line], number: int, text: str, shown: list[Shown]
    ) -> list[Line] | None:
        thread = _thread(said)
        if thread is None:
            return None
        given: list[dict[str, Any]] = [{"type": "localImage", "path": each.path} for each in shown]
        given.append({"type": "text", "text": text, "text_elements": []})
        params = {"threadId": thread, "input": given}
        return [{"id": f"{_TURN}{number}", "method": "turn/start", "params": params}]

    def interrupt(self, said: list[Line], number: int) -> list[Line]:
        thread, running = _thread(said), _running(said)
        if thread is None or running is None:
            return []
        params = {"threadId": thread, "turnId": running}
        return [{"id": f"interrupt-{number}", "method": "turn/interrupt", "params": params}]

    def answers(self, said: list[Line], answered: set[str]) -> list[tuple[str, Line]]:
        return [
            (
                str(event["id"]),
                {"id": event["id"], "error": {"code": -32000, "message": _NOT_ASKED}},
            )
            for event in said
            if "id" in event and "method" in event and str(event["id"]) not in answered
        ]

    def idle(self, said: list[Line], told: int) -> bool:
        if _answer(said, _THREAD) is None:
            return False
        if _thread(said) is None:
            return True
        answered = [
            event
            for event in said
            if str(event.get("id", "")).startswith(_TURN) and "method" not in event
        ]
        if len(answered) < told:
            return False
        turns = {
            str(cast(dict[str, Any], event["result"].get("turn") or {}).get("id"))
            for event in answered
            if isinstance(event.get("result"), dict)
        }
        return _running(said) is None and turns <= _completed(said)

    def session(self, said: list[Line]) -> str | None:
        return _thread(said)

    def outcome(self, said: list[Line], *, stopped: bool) -> Outcome:
        return outcome(said, stopped=stopped, version=self.install.version)

    def refused(self, said: list[Line]) -> Trouble | None:
        if not any(_REFUSED in _error_of(event) for event in said):
            return None
        return "bad_key" if _by_key(said) else "not_signed_in"

    def messages(self, said: list[Line]) -> list[dict[str, Any]]:
        return messages(said)

    def installed(self, home: str = "$HOME") -> str:
        """The pinned version's folder in the home folder."""
        return installed_in(HOME_FOLDER, self.install.version).replace("$HOME", home, 1)


def sign_in_command(install: Install) -> str:
    """The terminal command of the device sign-in: Codex installed when the pinned version isn't,
    then, unless a sign-in is kept already, `codex login --device-auth`, which prints the address
    to open and a one-time code (valid 15 minutes) and waits until the user enters it there; the
    sign-in it gets is kept in `CODEX_HOME`. Its output holds nothing secret."""
    pinned = Codex(install).installed()
    log = f'"$HOME/{HOME_FOLDER}/install.log"'
    setup = install_or_mark(install, pinned, "codex", output="/dev/null", log=log)
    words = f"Codex {install.version} couldn't be installed on the cloud computer."
    return (
        f'mkdir -p "$HOME/{HOME_FOLDER}" && ( {setup} ) || {{ echo'
        f" {shlex.quote(words)}; exit 3; }}; {_home(install)};"
        f' if [ -s "$CODEX_HOME/auth.json" ]; then echo {shlex.quote(ALREADY_SIGNED_IN)}; exit 0;'
        f' fi; NO_COLOR=1 exec "{pinned}/node_modules/.bin/codex" login --device-auth'
        " </dev/null"
    )


def _login_line() -> str:
    """Bash printing the sign-in by key, the key escaped for JSON from the shell's `k`, which
    holds it out of Codex's environment."""
    return (
        'k="${k//\\\\/\\\\\\\\}"; k="${k//\\"/\\\\\\"}";'
        ' printf \'%s\\n\' "{\\"id\\":\\"login\\",\\"method\\":\\"account/login/start\\",'
        '\\"params\\":{\\"type\\":\\"apiKey\\",\\"apiKey\\":\\"$k\\"}}"'
    )


def _home(install: Install) -> str:
    """Shell making `CODEX_HOME`, its own (0700), keeping its sign-in in a file, with the coding
    skills put there afresh as its user skills."""
    config = '"$CODEX_HOME/config.toml"'
    store = shlex.quote('cli_auth_credentials_store = "file"\n')
    return (
        f'export CODEX_HOME="{CODEX_HOME}"; mkdir -p "$CODEX_HOME/skills"'
        f' && chmod 700 "$CODEX_HOME"; grep -qs "^cli_auth_credentials_store" {config}'
        f" || {{ printf %s {store} | cat - {config} 2>/dev/null >{config}.new;"
        f" mv {config}.new {config}; }};"
        f' rm -rf "$CODEX_HOME/skills/atlas"'
        f' && {{ cp -R {shlex.quote(str(install.skills))} "$CODEX_HOME/skills/atlas" || true; }}'
    )


def outcome(said: list[Line], *, stopped: bool, version: str = "") -> Outcome:
    """How its last turn went, from what the process said: its last turn's end, or, with none, no
    sign-in, a refused key or sign-in, a thread it couldn't start or take up, an install that
    failed, its command stopped, or a crash."""
    thread = _thread(said)
    if NOT_INSTALLED in said:
        named = f"Codex {version}".strip()
        return Outcome("failed", f"{named} couldn't be installed.", "not_installed")
    if NOT_SIGNED_IN in said:
        words = (
            "Codex isn't signed in on the cloud computer, and no OpenAI API key"
            f" ({KEY_VARIABLE}) came with the job."
        )
        return Outcome("failed", words, "not_signed_in")
    if (login := _answer(said, _LOGIN)) is not None and "error" in login:
        return Outcome(
            "failed", f"Codex refused the OpenAI API key: {_said_error(login)}", "bad_key"
        )
    if (opened := _answer(said, _THREAD)) is not None and "error" in opened:
        return Outcome("failed", f"Codex couldn't take the job's thread: {_said_error(opened)}")
    ended = [e for e in said if e.get("method") == "turn/completed"]
    refused = next((_error_of(e) for e in said if _REFUSED in _error_of(e)), None)
    trouble: Trouble | None = None
    if refused is not None:
        trouble = "bad_key" if _by_key(said) else "not_signed_in"
    if ended:
        turn = cast(dict[str, Any], ended[-1].get("params", {}).get("turn") or {})
        if turn.get("status") == "completed":
            return Outcome("done", session=thread)
        if turn.get("status") == "interrupted":
            return Outcome("stopped", session=thread)
        return Outcome("failed", _error_of(ended[-1]) or "Codex failed.", trouble, thread)
    if refused is not None:
        whose = "the OpenAI API key" if trouble == "bad_key" else "Codex's sign-in"
        return Outcome("failed", f"OpenAI refused {whose}: {refused}", trouble, thread)
    if stopped:
        return Outcome("stopped", session=thread)
    return Outcome("failed", "Codex stopped without saying how it ended.", None, thread)


def device_sign_in(output: str) -> tuple[str, str] | None:
    """The address to open and the one-time code in the device sign-in's output, when it shows
    them."""
    plain = _ANSI.sub("", output)
    address = re.search(r"https://auth\.openai\.com/\S+", plain)
    code = re.search(r"\b[A-Z0-9]{4}-[A-Z0-9]{4,6}\b", plain)
    return (address.group(0), code.group(0)) if address and code else None


def _answer(said: list[Line], request: str) -> Line | None:
    """Codex's answer to the job's request `request`."""
    return next(
        (e for e in said if e.get("id") == request and "method" not in e),
        None,
    )


def _thread(said: list[Line]) -> str | None:
    """The thread Codex answered the job's thread request with."""
    answer = _answer(said, _THREAD)
    thread = cast(dict[str, Any], (answer or {}).get("result") or {}).get("thread")
    return str(cast(dict[str, Any], thread)["id"]) if isinstance(thread, dict) else None


def _running(said: list[Line]) -> str | None:
    """The turn Codex has started and not ended."""
    completed = _completed(said)
    for event in reversed(said):
        if event.get("method") == "turn/started":
            turn = str(cast(dict[str, Any], event.get("params", {}).get("turn") or {}).get("id"))
            return None if turn in completed else turn
    return None


def _completed(said: list[Line]) -> set[str]:
    return {
        str(cast(dict[str, Any], e.get("params", {}).get("turn") or {}).get("id"))
        for e in said
        if e.get("method") == "turn/completed"
    }


def _by_key(said: list[Line]) -> bool:
    return any(e.get("subtype") == _SIGNED_IN and e.get("by") == "key" for e in said)


def _said_error(answer: Line) -> str:
    return str(cast(dict[str, Any], answer.get("error") or {}).get("message") or "")


def _error_of(event: Line) -> str:
    """The words of an error line: Codex's retries, or a turn that failed."""
    params = cast(dict[str, Any], event.get("params") or {})
    match event.get("method"):
        case "error":
            return str(cast(dict[str, Any], params.get("error") or {}).get("message") or "")
        case "turn/completed":
            turn = cast(dict[str, Any], params.get("turn") or {})
            return str(cast(dict[str, Any], turn.get("error") or {}).get("message") or "")
        case _:
            return ""


@dataclass
class _Messages:
    """Codex's events as the coding job's transcript keeps messages (OpenCode's shape:
    `info.role`, and parts of text, reasoning and tools), so one transcript serves every coding
    agent. Each of its messages to the user closes an assistant message, so the job's last one is
    its final report."""

    said: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])
    open: bool = False

    def event(self, event: Line) -> None:
        params = cast(dict[str, Any], event.get("params") or {})
        if event.get("method") == "item/completed":
            self._item(cast(dict[str, Any], params.get("item") or {}))
        elif event.get("method") == "turn/completed":
            turn = cast(dict[str, Any], params.get("turn") or {})
            if turn.get("status") == "failed":
                error = {"name": "CodexError", "data": {"message": _error_of(event)}}
                self.said.append({"info": {"role": "assistant", "error": error}, "parts": []})
                self.open = False

    def _item(self, item: dict[str, Any]) -> None:
        match item.get("type"):
            case "userMessage":
                given = [
                    cast(dict[str, Any], each)
                    for each in cast(list[Any], item.get("content") or [])
                    if isinstance(each, dict)
                ]
                text = "\n".join(
                    str(each.get("text", "")) for each in given if each.get("type") == "text"
                )
                self.said.append(
                    {"info": {"role": "user"}, "parts": [{"type": "text", "text": text}]}
                )
                self.open = False
            case "agentMessage":
                self._add({"type": "text", "text": str(item.get("text", ""))})
                self.open = False
            case "reasoning":
                thought = cast(list[Any], item.get("summary") or item.get("content") or [])
                self._add({"type": "reasoning", "text": "\n".join(str(each) for each in thought)})
            case "commandExecution":
                command = str(item.get("command", ""))
                failed = item.get("exitCode") not in (0, None) or item.get("status") == "failed"
                self._tool(
                    "exec_command",
                    {"command": command},
                    command,
                    str(item.get("aggregatedOutput") or ""),
                    failed=failed,
                )
            case "fileChange":
                changes = cast(list[Any], item.get("changes") or [])
                paths = [
                    str(cast(dict[str, Any], each).get("path", ""))
                    for each in changes
                    if isinstance(each, dict)
                ]
                failed = item.get("status") == "failed"
                self._tool("apply_patch", {"changes": changes}, ", ".join(paths), "", failed=failed)
            case "mcpToolCall":
                name = f"{item.get('server', '')}.{item.get('tool', '')}"
                given = cast(dict[str, Any], item.get("arguments") or {})
                result = json.dumps(item.get("result") or item.get("error") or "")
                failed = item.get("status") == "failed"
                self._tool(name, given, name, result, failed=failed)
            case "webSearch":
                query = str(item.get("query", ""))
                self._tool("web_search", {"query": query}, query, "", failed=False)
            case _:
                return

    def _tool(
        self, name: str, given: dict[str, Any], title: str, output: str, *, failed: bool
    ) -> None:
        state = {
            "status": "error" if failed else "completed",
            "title": title[:500],
            "input": given,
            "output": output,
        }
        self._add({"type": "tool", "tool": name, "state": state})

    def _add(self, part: dict[str, Any]) -> None:
        if not self.open:
            self.said.append({"info": {"role": "assistant"}, "parts": []})
            self.open = True
        self.said[-1]["parts"].append(part)


def messages(said: list[Line]) -> list[dict[str, Any]]:
    """The job's messages, oldest first: each message it was told as it took it, and what Codex
    said and did."""
    kept = _Messages()
    for event in said:
        kept.event(event)
    return kept.said
