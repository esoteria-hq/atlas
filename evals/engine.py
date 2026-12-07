"""The engine an eval drives: Atlas's own app on a real model, in a throwaway ATLAS_HOME, with
one connected Google account holding the eval's mail (the tests' fake Google), and any other apps
the eval connects (`App`, each on its own fake).

Run evals from the repo root with `PYTHONPATH=.`; each press is a real, billed model call.
"""

import json
import os
import tempfile
import time
from collections.abc import Callable, Generator, Sequence
from contextlib import closing, contextmanager
from dataclasses import dataclass, replace
from typing import Any

from fastapi.testclient import TestClient
from openai import AsyncOpenAI

from atlas import config, paths
from atlas.api.app import create_app
from atlas.integrations.providers import Provider, Providers
from atlas.memory import your_voice
from atlas.store.db import connect
from evals.runner import trial_switches, vault_key
from tests.api.google_accounts import connect_google
from tests.api.rep_client import browser_beside, rep_client
from tests.api.rpc import Rpc
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.google_data import Mail

type Json = dict[str, Any]

REP_ADDRESS = "rowan@example.com"


@dataclass(frozen=True)
class Press:
    events: list[Json]

    @property
    def answer(self) -> str:
        return str(self.events[-1]["payload"]["text"])

    @property
    def tool_calls(self) -> list[tuple[str, Json]]:
        return [
            (event["payload"]["name"], event["payload"]["arguments"])
            for event in self.events
            if event["type"] == "tool.start"
        ]

    @property
    def answered_calls(self) -> list[tuple[str, Json]]:
        """The calls that returned without an error, as the run's record keeps them."""
        return [
            (event["payload"]["name"], event["payload"]["arguments"])
            for event in self.events
            if event["type"] == "tool.start"
            and event["payload"].get("status") == "completed"
            and not _failed(event["payload"].get("output"))
        ]

    @property
    def threads_read(self) -> list[str]:
        return [
            str(arguments.get("thread_id"))
            for name, arguments in self.tool_calls
            if name == "ReadEmailThread"
        ]


def recorded_steps(session_id: str) -> list[Json]:
    """A session's steps, oldest first, from the run's record: chats and Compose don't send them
    (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md)."""
    with closing(connect()) as database:
        rows = database.execute(
            "SELECT s.call_id, s.name, s.arguments, s.status, s.output FROM task_steps s"
            " JOIN tasks t ON t.id = s.task_id WHERE t.session_id = ? ORDER BY s.rowid",
            (session_id,),
        ).fetchall()
    return [
        {
            "type": "tool.start",
            "payload": {
                "tool_call_id": call_id,
                "name": name,
                "arguments": json.loads(arguments),
                "status": status,
                "output": output,
            },
        }
        for call_id, name, arguments, status, output in rows
    ]


def _failed(output: object) -> bool:
    if not isinstance(output, str):
        return True
    try:
        answer = json.loads(output)
    except json.JSONDecodeError:
        return False
    return isinstance(answer, dict) and "error" in answer


def routines_off(rpc: Rpc) -> None:
    for routine in rpc.call("routine.list")["routines"]:
        if routine["enabled"]:
            rpc.call("routine.set", {"routine_id": routine["id"], "enabled": False})


@dataclass(frozen=True)
class App:
    """An app the eval's user has connected besides Google."""

    provider: Provider
    connect: Callable[[Rpc, TestClient], object]
    config: str = ""


class Engine:
    """One user's Atlas: each press goes to their Compose session."""

    def __init__(self, rpc: Rpc) -> None:
        self._rpc = rpc
        self._seen: dict[str, int] = {}

    def press(self, instruction: str, screen: Json) -> Press:
        accepted = self._rpc.call("compose.submit", {"instruction": instruction, "screen": screen})
        events = self._rpc.events_until_complete()
        session = accepted["session_id"]
        steps = recorded_steps(session)
        seen, self._seen[session] = self._seen.get(session, 0), len(steps)
        return Press(steps[seen:] + events)


@contextmanager
def engine(
    model: str,
    mail: list[Mail],
    *,
    openai: AsyncOpenAI | None = None,
    voice: str | None = None,
    apps: Sequence[App] = (),
) -> Generator[Engine]:
    """A fresh profile on `model` whose Gmail holds `mail`, with `apps` connected after it.

    `openai` stands in for the real OpenAI; left out, every call is billed. `voice` is the user's
    voice as already learned; without it, connecting the mailbox learns one from their mail.
    """
    with tempfile.TemporaryDirectory() as home:
        os.environ["ATLAS_HOME"] = home
        os.environ["ATLAS_VAULT_KEY"] = vault_key()
        if switches := trial_switches() + "".join(app.config for app in apps):
            paths.config_file().write_text(switches)
        if voice:
            your_voice.save(voice, at=time.time())
        google = FakeGoogle()
        google.mailbox(REP_ADDRESS).add(*mail)
        app = create_app(
            openai=openai,
            providers=Providers(
                google.provider(), FakeMicrosoft().provider(), *(app.provider for app in apps)
            ),
            language_model=replace(config.language_model(), model=model),
        )
        with (
            rep_client(app) as client,
            client.websocket_connect("/ws") as socket,
            browser_beside(client) as browser,
        ):
            rpc = Rpc(socket)
            connect_google(rpc, browser, google, REP_ADDRESS)
            for app in apps:
                app.connect(rpc, browser)
            yield Engine(rpc)
