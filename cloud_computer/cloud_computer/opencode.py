"""Atlas's coding agent: OpenCode 2's server (`opencode serve`, its `/api` routes and its event
stream) at the version `coding_agent/package-lock.json` pins, how it is started for a coding job
and how the service drives it over loopback.

It runs as a terminal command in the job's task folder, so it works in the home folder's sandbox
like any command, with one OpenAI-compatible provider, the engine's model relay, keyed by the job's
token from its environment (`TOKEN_VARIABLE`), never a model key. Its sessions run the primary
agent `atlas` its configuration defines, whose system text is Atlas's (the job's brief), so
OpenCode's own prompt never reaches the model. It runs unattended: every permission allowed but a
question, a folder outside its repository, a loop it can't break and the secrets a .env file
holds, each refused rather than asked, since nobody is there to answer; no web search, no sharing
or updating itself (.scratch/coding-agents/issues/18-…), and none of its built-in skills that work
outside the job (`BUILT_IN_SKILLS_OFF`, issue 21). Its basic auth (user `opencode`) takes a
password made for each start, so nothing else on the machine drives it.
"""

import asyncio
import json
import shlex
from pathlib import Path
from typing import Any, Literal, cast

import aiohttp

from cloud_computer.contracts_coding import ModelRelay

# The installed release, a copy of this project (`provision.sh`, `service`).
RELEASE = Path("/opt/cloud-computer/current")
# Where the image installs it (`provision.sh`, from `coding_agent/package-lock.json`).
BINARY = RELEASE / "coding_agent/node_modules/.bin/opencode"
# The coding skills every job is given (`coding_agent/skills/`), outside the repository, so they
# are never the repository's own and a checkout's skills folders never carry them into Atlas's.
SKILLS = RELEASE / "coding_agent/skills"
TOKEN_VARIABLE = "CODING_JOB_TOKEN"
PASSWORD_VARIABLE = "OPENCODE_SERVER_PASSWORD"
# The provider and model names OpenCode knows the relay by; the relay calls Atlas's own model.
PROVIDER = "atlas"
MODEL = "coding"
# The agent a job's session runs, and what its system text starts with before the job's brief.
AGENT = "atlas"
IDENTITY = "You are Atlas's coding agent."
# OpenCode's built-in subagents, which the `atlas` agent may hand part of its work to, each told
# who it works for in place of OpenCode's own prompt (their descriptions stay OpenCode's).
SUBAGENTS = {
    "general": "You are a helper of Atlas's coding agent, working in the job's repository. Do the"
    " task you are given, then say plainly what you did or found.",
    "explore": "You are a helper of Atlas's coding agent, working in the job's repository. Find the"
    " files and code the task asks about, as thoroughly as it says, without changing anything,"
    " then say plainly what you found and where.",
}
# What OpenCode is told the model holds; the relay's model takes at least this much.
CONTEXT_TOKENS = 128_000
OUTPUT_TOKENS = 32_000
# OpenCode's own rules come first and the last rule that matches wins: everything is allowed,
# then what would ask a person is refused, since nobody answers a coding job.
PERMISSIONS = [
    {"action": "*", "resource": "*", "effect": "allow"},
    {"action": "question", "resource": "*", "effect": "deny"},
    {"action": "external_directory", "resource": "*", "effect": "deny"},
    {"action": "doom_loop", "resource": "*", "effect": "deny"},
    {"action": "read", "resource": "*.env", "effect": "deny"},
    {"action": "read", "resource": "*.env.*", "effect": "deny"},
    {"action": "read", "resource": "*.env.example", "effect": "allow"},
]
# OpenCode's built-in skills that work outside the job, turned off by its policies: `report` files
# an issue on OpenCode's GitHub with `gh`, `opencode` is about setting OpenCode itself up, and
# `browser` drives the in-app browser of OpenCode's desktop app, which a job doesn't have. Atlas's
# coding skills and the repository's own stay.
BUILT_IN_SKILLS_OFF = ("report", "opencode", "browser")
_ASKED = 30.0
_PAGE = 200
# The events that end a session's turn (`session.execution.<outcome>`).
_TURN_ENDS = frozenset(
    f"session.execution.{outcome}" for outcome in ("succeeded", "failed", "interrupted")
)

# How a session's turn (OpenCode's execution) settled.
type Outcome = Literal["succeeded", "failed", "interrupted"]
# How a reply reaches a running turn: at its next step (steer) or after its reply (queue).
type Delivery = Literal["steer", "queue"]
# What waiting on a session brings: its outcome once it settled, a step of its that ended, or
# nothing within the time waited.
type News = Outcome | Literal["stepped"] | None


def system(brief: str) -> str:
    """The `atlas` agent's system text: who it is, then the job's brief."""
    return f"{IDENTITY}\n\n{brief}" if brief else IDENTITY


def config(relay: ModelRelay, brief: str) -> dict[str, Any]:
    """OpenCode's configuration for one job: the relay as its one provider, on the Responses wire
    (`@ai-sdk/openai`), as Atlas's own calls are
    (docs/adr/2026-10-24-models-run-on-any-responses-api.md), the `atlas` agent as its default,
    and the coding skills, which the model sees by name and description and loads with OpenCode's
    `skill` tool. OpenCode's subagents are told who they work for too, so none of its own prompts
    reaches the model."""
    return {
        "$schema": "https://opencode.ai/config.json",
        "model": f"{PROVIDER}/{MODEL}",
        "default_agent": AGENT,
        "update": "disable",
        "share": "disabled",
        "websearch": False,
        "skills": [str(SKILLS)],
        "permissions": PERMISSIONS,
        "policies": [
            {"action": "skill.use", "resource": skill, "effect": "deny"}
            for skill in BUILT_IN_SKILLS_OFF
        ],
        "providers": {
            PROVIDER: {
                "package": "aisdk:@ai-sdk/openai",
                "name": "Atlas",
                "settings": {"baseURL": relay.base_url, "apiKey": "{env:" + TOKEN_VARIABLE + "}"},
                "models": {
                    MODEL: {
                        "name": "Atlas's model",
                        # Atlas's model sees pictures, so a job's images reach it as images.
                        "capabilities": {
                            "tools": True,
                            "input": ["text", "image"],
                            "output": ["text"],
                        },
                        "limit": {"context": CONTEXT_TOKENS, "output": OUTPUT_TOKENS},
                    }
                },
            }
        },
        "agents": {
            AGENT: {"mode": "primary", "description": IDENTITY, "system": system(brief)},
            **{name: {"system": told} for name, told in SUBAGENTS.items()},
        },
    }


def command(binary: Path, port: int, relay: ModelRelay, brief: str) -> str:
    """The terminal command that serves OpenCode on loopback `port` until it is stopped: a server
    of the job's own, in its task's sandbox, rather than OpenCode's shared background service."""
    configured = json.dumps(config(relay, brief), separators=(",", ":"))
    return (
        f"OPENCODE_CONFIG_CONTENT={shlex.quote(configured)} exec {shlex.quote(str(binary))} "
        f"serve --hostname 127.0.0.1 --port {port}"
    )


class OpenCodeDown(Exception):
    """The server didn't answer, or answered with an error."""


class OpenCode:
    """One running OpenCode server, by its port and password, working in the job's repository
    (`directory`)."""

    def __init__(self, port: int, password: str, directory: str) -> None:
        self._base = f"http://127.0.0.1:{port}"
        self._headers = {"Authorization": aiohttp.encode_basic_auth("opencode", password)}
        self._directory = directory

    async def answering(self) -> bool:
        try:
            await self._ask("GET", "/api/session/active")
        except OpenCodeDown:
            return False
        return True

    async def new_session(self, title: str) -> str:
        """A session of the `atlas` agent in the repository."""
        body = {"title": title, "agent": AGENT, "location": {"directory": self._directory}}
        made = cast(dict[str, Any], await self._ask("POST", "/api/session", body))
        return str(made["data"]["id"])

    async def prompt(
        self,
        session: str,
        text: str,
        files: list[dict[str, Any]] | None = None,
        delivery: Delivery = "steer",
    ) -> None:
        """Tell the session `text` with `files` (an image OpenCode reads from its file:// URI and
        shows the model). An idle session starts a turn with it at once; a running one takes it
        at its next step (`steer`) or after its current reply (`queue`)."""
        body: dict[str, Any] = {"text": text, "delivery": delivery}
        if files:
            body["files"] = files
        await self._ask("POST", f"/api/session/{session}/prompt", body)

    async def interrupt(self, session: str) -> None:
        """Stop the session's running turn now; its step in flight ends aborted."""
        await self._ask("POST", f"/api/session/{session}/interrupt")

    async def settled(self, session: str) -> Outcome | None:
        """How the session's last turn ended once it is idle with nothing waiting; None while a
        turn runs or a message waits to start one."""
        active = cast(dict[str, Any], await self._ask("GET", "/api/session/active"))
        if session in active["data"]:
            return None
        waiting = cast(dict[str, Any], await self._ask("GET", f"/api/session/{session}/inbox"))
        if waiting["data"]:
            return None
        found = cast(dict[str, Any], await self._ask("GET", f"/api/session/{session}"))
        return cast(Outcome | None, found["data"].get("outcome"))

    async def news(self, session: str, quiet: float) -> News:
        """Wait on the server's event stream for the session's next news: its outcome once its
        turn settled (checked again on each turn's end, so a reply that started the next turn is
        no end), "stepped" when a step of its ended, or None after `quiet` seconds of neither.
        OpenCodeDown when the stream can't be read."""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + quiet
        unbounded = aiohttp.ClientTimeout(total=None, sock_connect=_ASKED)
        try:
            async with (
                aiohttp.ClientSession(headers=self._headers, timeout=unbounded) as client,
                client.get(self._base + "/api/event") as stream,
            ):
                if stream.status >= 400:
                    raise OpenCodeDown(f"OpenCode answered {stream.status} to its event stream.")
                if (outcome := await self.settled(session)) is not None:
                    return outcome
                while (left := deadline - loop.time()) > 0:
                    try:
                        line = await asyncio.wait_for(stream.content.readline(), left)
                    except TimeoutError:
                        return None
                    if not line:
                        raise OpenCodeDown("OpenCode's event stream ended.")
                    kind = _event_of(line, session)
                    if kind == "session.step.ended":
                        return "stepped"
                    if kind in _TURN_ENDS and (outcome := await self.settled(session)) is not None:
                        return outcome
        except (aiohttp.ClientError, OSError) as error:
            raise OpenCodeDown(f"OpenCode's event stream broke: {type(error).__name__}.") from error
        return None

    async def messages(self, session: str) -> list[dict[str, Any]]:
        """What was said in the session, oldest first, in the shape every coding agent's
        transcript shares (`said`)."""
        found: list[dict[str, Any]] = []
        cursor = ""
        while True:
            # The first page sets the order; a cursor carries it on, and OpenCode refuses both.
            place = f"cursor={cursor}" if cursor else "order=asc"
            page = cast(
                dict[str, Any],
                await self._ask("GET", f"/api/session/{session}/message?{place}&limit={_PAGE}"),
            )
            found += cast(list[dict[str, Any]], page["data"])
            places: dict[str, Any] = page.get("cursor") or {}
            cursor = str(places.get("next") or "")
            if len(page["data"]) < _PAGE or not cursor:
                return [each for message in found if (each := said(message)) is not None]

    async def _ask(self, method: str, path: str, body: object | None = None) -> object:
        timeout = aiohttp.ClientTimeout(total=_ASKED)
        try:
            async with (
                aiohttp.ClientSession(headers=self._headers, timeout=timeout) as client,
                client.request(method, self._base + path, json=body) as answer,
            ):
                if answer.status >= 400:
                    raise OpenCodeDown(f"OpenCode answered {answer.status} to {path}.")
                text = await answer.text()
        except (aiohttp.ClientError, TimeoutError) as error:
            raise OpenCodeDown(f"OpenCode didn't answer {path}: {type(error).__name__}.") from error
        return json.loads(text) if text else None


def _event_of(line: bytes, session: str) -> str | None:
    """The type of the event a `data:` line of the stream carries when it is about `session`."""
    if not line.startswith(b"data:"):
        return None
    try:
        event = json.loads(line[5:])
    except ValueError:
        return None
    if not isinstance(event, dict):
        return None
    shaped = cast(dict[str, Any], event)
    about = shaped.get("data")
    if not isinstance(about, dict) or cast(dict[str, Any], about).get("sessionID") != session:
        return None
    return str(shaped.get("type"))


def said(message: dict[str, Any]) -> dict[str, Any] | None:
    """An OpenCode 2 message as every coding agent's transcript holds one (`coding_files`,
    `coding_receipts`): its role, its error, and its text, reasoning, tool and file parts. A turn
    that ended with an error says it as the coding agent's; any other kind of message is left
    out."""
    kind = message.get("type")
    if kind == "user":
        files = cast(list[dict[str, Any]], message.get("files") or [])
        return {
            "info": {"role": "user"},
            "parts": [
                {"type": "text", "text": str(message.get("text") or "")},
                *({"type": "file", "filename": _file_name(each)} for each in files),
            ],
        }
    error = _error(message.get("error"))
    if kind == "assistant":
        content = cast(list[dict[str, Any]], message.get("content") or [])
        info: dict[str, Any] = {"role": "assistant", **({"error": error} if error else {})}
        return {"info": info, "parts": [part for each in content if (part := _part(each))]}
    if kind == "idle" and error:
        return {"info": {"role": "assistant", "error": error}, "parts": []}
    return None


def _part(part: dict[str, Any]) -> dict[str, Any] | None:
    kind = part.get("type")
    if kind in ("text", "reasoning"):
        return {"type": kind, "text": str(part.get("text") or "")}
    if kind != "tool":
        return None
    state = cast(dict[str, Any], part.get("state") or {})
    given = cast(dict[str, Any], state.get("input") or {})
    content = cast(list[dict[str, Any]], state.get("content") or [])
    shown: dict[str, Any] = {
        "status": str(state.get("status") or ""),
        "title": str(given.get("description") or ""),
        "input": given,
        "output": "\n".join(str(each.get("text") or "") for each in content),
    }
    if (error := _error(state.get("error"))) is not None:
        shown["error"] = error["data"]["message"]
    return {"type": "tool", "tool": str(part.get("name") or ""), "state": shown}


def _error(error: object) -> dict[str, Any] | None:
    if not isinstance(error, dict):
        return None
    shaped = cast(dict[str, Any], error)
    return {"name": str(shaped.get("type")), "data": {"message": str(shaped.get("message"))}}


def _file_name(file: dict[str, Any]) -> str:
    """A prompt file's name: as it was given, else the last part of its URI."""
    source: dict[str, Any] = file.get("source") or {}
    uri = str(file.get("uri") or source.get("uri") or "")
    return str(file.get("name") or uri.rsplit("/", 1)[-1])
