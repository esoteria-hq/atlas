"""Chat's Take over asks for the connection instead (`atlas.tools.connect_first`) when the page
is a site of an app the user can connect and hasn't."""

import json
from contextlib import closing

from atlas.memory.store import MemoryStore
from atlas.store import reviewed_calls, sessions, tasks
from atlas.store.db import connect
from atlas.store.reviewed_calls import LetGo
from atlas.store.sessions import Message
from atlas.tools.cloud_computer import browser_ask_user
from atlas.tools.registry import ToolContext
from atlas.tools.tool_context import RunContext, ServiceContext
from tests.fakes.fake_cloud_computer import Unasked

NOW = 1_800_000_000.0
TAKE_OVER = {"reason": "auth", "instruction": "Sign in"}


class _Connectable:
    def connectable(self, name: str) -> bool:
        return name in {"hubspot", "salesforce"}

    async def wait(self, seconds: float, /) -> None:
        raise AssertionError("Take over waits on no provider")


def _taken_over_after(page: str) -> dict[str, object]:
    with closing(connect()) as database:
        sessions.create_session(database, "chat", source="chat", model="", now=NOW)
        message = sessions.add_message(database, "chat", Message("user", "Read my deals"), now=NOW)
        task = tasks.begin(
            database,
            session_id="chat",
            message_id=message,
            instruction="Read my deals",
            trigger="chat",
            toolset="chat",
            owner="test",
            now=NOW,
        )
        reviewed_calls.record(
            database,
            session_id="chat",
            task_id=task.id,
            tool="OpenUrl",
            about=None,
            url=page,
            let_go=LetGo("auto_review"),
            now=NOW,
        )
        context = ToolContext(
            "chat",
            MemoryStore(),
            database,
            services=ServiceContext(cloud_computer=Unasked(), providers=_Connectable()),
            run_state=RunContext(trigger="chat", task=task),
        )
        return json.loads(browser_ask_user(TAKE_OVER, context))


def test_take_over_in_chat_on_a_site_of_an_app_asks_to_connect_it_instead() -> None:
    refused = _taken_over_after("https://acme.lightning.force.com/lightning/o/Opportunity/list")

    assert "This page is Salesforce's" in str(refused["error"])
    assert "AskToConnect with connector 'salesforce'" in str(refused["error"])


def test_take_over_in_chat_on_a_site_of_no_app_hands_the_user_the_screen() -> None:
    asked = _taken_over_after("https://portal.acme-widgets.example/invoices")

    assert "error" not in asked
    assert asked["waiting_for"] == "the user to take over, do it, and hand back"
