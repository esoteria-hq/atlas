"""Batch regressions preserve outcome continuation and safe background communication authority."""

import json
import time
from typing import Any

from atlas.api.app import create_app
from atlas.integrations.providers import Providers
from tests.api.open_item_steps import perform
from tests.api.open_item_writes import file_call
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.api.test_proactive_card_recovery import waiting_card
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.store.rolodex_page_records import keep, person
from tests.waits import until


def item_output(fake: FakeOpenAI) -> dict[str, Any]:
    return next(
        json.loads(part["output"])["item"]
        for request in reversed(fake.requests)
        for part in reversed(request["input"])
        if part.get("type") == "function_call_output" and '"item"' in part["output"]
    )


def seed_scope_promise() -> str:
    scope = {
        "who": "user",
        "what": "Send scope",
        "due": "2026-10-16",
        "source": "raw/2026/10/mt-1.md",
    }
    keep(person("Priya Shah", "priya@acme.com", owes=[scope]))
    return "people/priya-shah.md#Send scope"


def prepare_renewal_question(fake_openai: FakeOpenAI, clock: MovableClock, promise: str) -> None:
    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            file_call(
                {
                    "action": "add",
                    "goal_key": "still-pending-renewal",
                    "source_refs": [
                        {"source": "mail.thread", "connection_id": "acme", "resource": str(i)}
                        for i in range(29)
                    ]
                    + [
                        {
                            "source": "atlas.commitment",
                            "connection_id": "local",
                            "resource": promise,
                        }
                    ],
                    "text": "Prepare the scope.",
                    "done_when": "Renewal accepted.",
                    "next": "Prepare scope, then follow acceptance.",
                    "waiting_on": "user",
                    "check_at": clock().timestamp() + 86400,
                    "evidence": "Quoted scope promise is one stage of the unfinished renewal.",
                }
            ),
        )
    )
    fake_openai.reply(
        ToolCall(
            "AskUserQuestion",
            {
                "questions": [
                    {
                        "question": "Which term should the scope use?",
                        "options": ["One year", "Three years"],
                    }
                ]
            },
        )
    )


def test_obsolete_promise_question_does_not_cancel_the_advanced_outcome_check(
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    promise = seed_scope_promise()
    prepare_renewal_question(fake_openai, clock, promise)
    app = create_app(
        openai=fake_openai.client(),
        providers=Providers(),
        clock=clock,
        observe_sources=True,
        learn_your_voice=False,
    )
    with rep_client(app) as browser, browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        card = waiting_card(rpc)
        question = rpc.call("task.questions", {"task_id": card["id"]})
        item = item_output(fake_openai)
        fake_openai.reply(
            ToolCall(
                "UpdateOpenItems",
                file_call(
                    {
                        "action": "advance",
                        "id": item["id"],
                        "expected_revision": 1,
                        "text": "Scope sent; acceptance remains.",
                        "next": "Follow renewal acceptance.",
                        "waiting_on": "them",
                        "check_at": clock().timestamp() + 172800,
                        "evidence": (
                            "Rep fulfilled the scope promise; the renewal remains unfinished."
                        ),
                    }
                ),
            )
        )
        fake_openai.reply("The renewed source stage was tracked quietly.")
        keep(person("Priya Shah", "priya@acme.com"))
        until(
            lambda: (
                len(fake_openai.requests) >= 4
                and not any(
                    task["status"] in {"ready", "running"}
                    for task in rpc.call("task.list")["tasks"]
                )
            )
        )
        assert item_output(fake_openai)["revision"] == 2
        assert len(item_output(fake_openai)["source_refs"]) == 30
        rpc.call(
            "task.answer",
            {"task_id": card["id"], "question_id": question["question_id"], "text": "One year"},
        )
        until(
            lambda: (
                rpc.call("execution.get", {"task_id": card["id"]})["card"]["task"]["status"]
                == "stopped"
            )
        )
        time.sleep(0.7)
        session = rpc.call("session.create")["session_id"]
        current = perform(fake_openai, rpc, session, {"action": "get", "id": item["id"]})["item"]
        assert current["status"] == "open"
        assert current["monitoring"] == "active", current
        assert current["check_at"] > clock().timestamp()
