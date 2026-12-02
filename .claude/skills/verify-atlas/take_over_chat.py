"""Chats whose computerUse Subagent asks the user to take over, for `productivity-engine.py`
(features/cloud-computer.md, The chat's ask card): asked to read their leads on Sales Navigator,
Atlas hands the page to a Subagent, which opens it on the fixture's pretend cloud computer and asks
the user for a step only they can do (`RequestTakeOver`, reason `other`). The chat's newest reply
then carries the ask card (`Atlas needs you for a step only you can do`, with Skip, I'm done and
Take over); the Hand back carries the Subagent on to its report, and the chat answers it. Each
chat in `ASKS` scripts its own run, so one ask can end with I'm done and another with Skip."""

import json
from typing import Any

from card_tour import say  # beside this file, on the script's path

from tests.api.tool_runs import in_computer_use
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.side_calls import is_side_call, is_title_call

type Json = dict[str, Any]

URL = "https://www.linkedin.com/sales/home"
REPORT = "Read after the user's hand back."
INSTRUCTION = "Sign in to Sales Navigator and approve the code on your phone, then hand back."

# What the user asks, the job the Subagent is given, and the chat's title.
ASKS: dict[str, tuple[str, str]] = {
    "Read my open leads on Sales Navigator": (
        "Open Sales Navigator and read the user's open leads.",
        "Sales Navigator leads",
    ),
    "Read my saved accounts on Sales Navigator": (
        "Open Sales Navigator and read the user's saved accounts.",
        "Sales Navigator accounts",
    ),
}


def take_over_chats(model: FakeOpenAI, computer: FakeCloudComputer) -> None:
    computer.page(URL, title="Sales Navigator", snapshot="[1]<h1>Sign in to Sales Navigator</h1>")
    for asked, (job, title) in ASKS.items():
        _chat(model, asked, job, title)


def _chat(model: FakeOpenAI, asked: str, job: str, title: str) -> None:
    def titling(body: Json) -> bool:
        return is_title_call(body) and asked in json.dumps(body, ensure_ascii=False)

    def chat(body: Json) -> bool:
        return (
            not in_computer_use(body)
            and not is_side_call(body)
            and asked in json.dumps(body.get("input"), ensure_ascii=False)
        )

    def helper(body: Json) -> bool:
        return in_computer_use(body) and job in json.dumps(body, ensure_ascii=False)

    def reported(body: Json) -> bool:
        return chat(body) and REPORT in json.dumps(body.get("input"), ensure_ascii=False)

    start = {
        "subagent_type": "computerUse",
        "description": "Open Sales Navigator",
        "prompt": job,
        "run_in_background": False,
    }
    take_over = {"reason": "other", "instruction": INSTRUCTION}
    model.fallback_reply(json.dumps({"title": title}), when=titling)
    model.reply(say("Opening Sales Navigator."), ToolCall("Task", start), when=chat)
    model.fallback_reply(say("Over to you on the Screen.", end_turn=True), when=chat)
    # The newest fallback that fits answers: the helper's report, once the chat has it.
    model.fallback_reply(say("Done: I read it.", end_turn=True), when=reported)
    model.reply(ToolCall("OpenUrl", {"url": URL}), when=helper)
    model.reply(ToolCall("RequestTakeOver", take_over), when=helper)
    model.fallback_reply(f"Status: done\n{REPORT}", when=helper)
