"""A run that waited for other work carries on knowing what changed while it waited, and its reply
on a thread where other work's draft waits for the user goes as news does
(docs/adr/2026-11-16-news-never-waits-behind-the-users-decision.md): refused while that card
waits on the user's decision, saying to withdraw it if what the run found changes it."""

import json
from contextlib import closing
from datetime import timedelta
from typing import Any, cast

from fastapi.testclient import TestClient

from atlas.store.db import connect
from tests.api.open_item_writes import file_call
from tests.api.rpc import Rpc
from tests.api.test_one_run_per_open_item import (
    DANA,
    ORDER_FORM,
    SIGNED,
    a_reply_on,
    about,
    arrives,
    connected,
    output_of,
    requests_of,
    wake_up_on,
)
from tests.api.test_one_run_per_open_item import app_options as app_options
from tests.api.test_one_run_per_open_item import clock as clock
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation
from tests.waits import until

type Body = dict[str, Any]


def carries_on(body: Body) -> bool:
    """A request of DocuSign's run once it carries on after waiting on Dana's thread."""
    return about(SIGNED)(body) and "working on thread dana-thread" in json.dumps(conversation(body))


def a_redraft_on(thread: str) -> ToolCall:
    """DocuSign's run's own reply to Dana, in words her draft doesn't have."""
    call = a_reply_on(thread, "redraft")
    arguments = cast(Body, call.arguments)
    words = "Hi Dana, DocuSign shows the order form fully signed; I'll send the copy today."
    redraft = {**arguments, "arguments": {**arguments["arguments"], "body": words}}
    return ToolCall(call.name, redraft, call_id="redraft")


def card_on(thread: str) -> str:
    with closing(connect()) as database:
        [task_id] = database.execute(
            "SELECT task_id FROM proactive_observations "
            "WHERE json_extract(context_json,'$.message.thread_id')=?",
            (thread,),
        ).fetchone()
    return str(task_id)


def test_a_run_that_waited_is_told_what_changed_and_its_redraft_goes_as_news_does(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    """Live run 2026-11-15-20-02-39-56862: DocuSign's run waited on Dana's thread while her run
    drafted her reply, which already said the form was signed. Carrying on, it ran its draft
    again at once, a second reply to Dana beside hers, and then withdrew her card."""
    account = connected(rpc, browser, fake_google, fake_openai)
    on_danas_thread = {
        **ORDER_FORM,
        "source_refs": [
            {"source": "mail.thread", "connection_id": account, "resource": "dana-thread"}
        ],
    }
    dana = Hold()
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call(on_danas_thread)), when=about(DANA))
    fake_openai.reply(dana, a_reply_on("dana-thread", "dana-reply"), when=about(DANA))
    fake_openai.reply("Dana has a reply saying the form is signed.", when=about(DANA))
    fake_openai.reply(a_reply_on("dana-thread", "signed-reply"), when=about(SIGNED))
    fake_openai.reply(a_redraft_on("dana-thread"), when=carries_on)
    fake_openai.reply("Dana's draft already says the form is signed.", when=about(SIGNED))

    arrives(fake_google, clock, account, "dana-thread", DANA)
    dana.wait_reached()
    try:
        arrives(fake_google, clock, account, "docusign-thread", SIGNED)
        until(lambda: requests_of(fake_openai, SIGNED))
        assert until(lambda: wake_up_on("docusign-thread") == ("ready", None))
        clock.now += timedelta(seconds=5)
    finally:
        dana.release()

    assert "dana-thread" in output_of(fake_openai, "signed-reply")["error"]

    assert until(lambda: (wake_up_on("docusign-thread") or ("",))[0] in {"completed", "waiting"})
    danas_card = card_on("dana-thread")
    drafts = rpc.call("approval.list")["cards"]
    assert len(drafts) == 1, (
        "the run that waited drafted again beside the draft waiting for the user"
    )
    [draft] = drafts
    redraft = output_of(fake_openai, "redraft")
    assert "waits on the user's decision" in redraft.get("error", ""), redraft
    assert "withdraw_card" in redraft["error"] and danas_card in redraft["error"], redraft
    [resumed] = [body for body in fake_openai.requests if carries_on(body)][:1]
    told = json.dumps(resumed)
    assert "Since this work began" in told and danas_card in told, told
    assert draft["summary"] in told or "Re: " + DANA in told, told
