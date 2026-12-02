"""A money check's first message: a small context whole, a long one cut to a brief whose cut
sources show their start, the lines further on that name money and their end, saved with their
sources for Read and SearchFiles to read on from where each excerpt stops."""

import json
import re
from contextlib import closing
from typing import Any

from pytest import MonkeyPatch

from atlas.source_refs import read_sources
from atlas.store import saved_results
from atlas.store.db import connect
from tests.api.atlas_card_results import settled
from tests.api.rpc import Rpc
from tests.api.test_atlas_card_contract import routine_run
from tests.api.test_financial_engine import assessed, financial_call
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_tavily import FakeTavily


def _first(fake: FakeOpenAI) -> dict[str, Any]:
    return next(r for r in fake.isolated_requests if financial_call(r))


def _message(request: dict[str, Any]) -> str:
    return "\n".join(
        str(item["content"])
        for item in request["input"]
        if item.get("role") == "user" and isinstance(item.get("content"), str)
    )


def _context_in(message: str) -> str:
    """The context as the money check's first message gives it."""
    head, found, rest = message.partition('Its context (source "context"):\n')
    assert found, head[:400]
    return rest.split("\nAuthenticated user statements", 1)[0]


def _brief(fake: FakeOpenAI) -> str:
    return _context_in(_message(_first(fake)))


def _output(fake: FakeOpenAI, call_id: str) -> Any:
    return next(
        json.loads(p["output"])
        for r in fake.isolated_requests
        for p in r["input"]
        if p.get("type") == "function_call_output" and p.get("call_id") == call_id
    )


def _check_session(task: str) -> str:
    with closing(connect()) as database:
        (session,) = database.execute(
            "SELECT session_id FROM financial_cards WHERE card_key=?", (f"execution:{task}",)
        ).fetchone()
    return str(session)


_READ_ON = re.compile(r"Read (saved/([a-z0-9-]+)\.txt) with offset (\d+)")


def _read_on(request: dict[str, Any]) -> dict[str, Any]:
    """The Read the brief's first cut source says reads on from where its excerpt stops."""
    pointer = _READ_ON.search(_context_in(_message(request)))
    assert pointer is not None
    return {"path": pointer[1], "offset": int(pointer[3]), "limit": 1}


def test_a_money_check_starts_from_a_short_brief_and_reads_the_rest_of_a_source(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_tavily: FakeTavily, monkeypatch: MonkeyPatch
) -> None:
    # Live 2026-11-05..10: the first message carried the work's last 12 results whole, ~80K
    # characters typically and up to 533K. Grok Bot's reviewer reads a capped slice of each
    # message instead (sand-eval-runner.cjs:545051-545056).
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test-key")
    filler = "Acme's quarterly notes cover onboarding, security reviews and the roadmap. " * 50
    pages = {
        f"https://acme.test/notes-{n}": filler
        + ("The pilot fee is 12,500 USD for the 90-day pilot. " if n == 1 else "")
        + filler
        for n in range(3)
    }
    for url, text in pages.items():
        fake_tavily.page(url, text)
    for n in range(4):
        fake_openai.reply(
            ToolCall("WebFetch", {"urls": list(pages), "max_chars": 50_000}, call_id=f"notes-{n}")
        )
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": "Send Acme the pilot proposal",
                "text": "Dana asked for the pilot proposal after the call.",
                "category": "grow",
                "reason": "A paid pilot.",
            },
        )
    )
    for call_id, path in (("elsewhere", "notepad/plans.md"), ("climbing", "saved/../notepad")):
        fake_openai.reply(
            ToolCall("Read", {"path": path}, call_id=call_id), isolated=True, when=financial_call
        )
    fake_openai.reply(
        ToolCall("Read", _read_on, call_id="read-on"), isolated=True, when=financial_call
    )
    fake_openai.reply(
        ToolCall("SearchFiles", {"pattern": "pilot fee", "path": "saved/"}, call_id="found"),
        isolated=True,
        when=financial_call,
    )
    fake_openai.reply(
        ToolCall(
            "SubmitFinancialFindings",
            {
                "category": "grow",
                "reason": "The pilot earns its fee once signed.",
                "goal": "Sign the Acme pilot",
                "success_condition": "Acme signs and pays the pilot fee.",
                "evidence": [{"source": "found", "quote": "The pilot fee is 12,500 USD"}],
                "identity": {"source": "found", "resource": "90-day pilot", "scope": "pilot fee"},
                "amount": {"unit_amount": "12500", "currency": "USD"},
            },
        ),
        isolated=True,
        when=financial_call,
    )
    task = routine_run(rpc)
    settled(rpc, task)
    card = assessed(rpc, task, fake_openai)
    assert card["financial"]["amount_cents"] == 1_250_000
    brief = _brief(fake_openai)
    assert len(brief) <= 40_000, len(brief)
    assert "Dana asked for the pilot proposal after the call." in _message(_first(fake_openai))
    # The fee sits in the middle the brief leaves out: its line still shows, by its number.
    assert re.search(r"\n\d+\|[^\n]*The pilot fee is 12,500 USD", brief), brief

    assert "only its saved results" in _output(fake_openai, "elsewhere")["error"]
    assert "error" in _output(fake_openai, "climbing")
    assert "content" not in _output(fake_openai, "climbing")

    # Reading on from the offset the brief gives starts at the line after its excerpt.
    pointer = _READ_ON.search(brief)
    assert pointer is not None
    saved = saved_results.lines(_check_session(task), pointer[2])
    offset = int(pointer[3])
    excerpt = brief[: brief.rindex("\n[Cut here", 0, pointer.start())]
    assert excerpt.endswith("\n" + saved[offset - 2])
    assert _output(fake_openai, "read-on")["content"] == f"{offset}|{saved[offset - 1]}"

    # What the check read on keeps the sources of the work that read it, so a finding citing it
    # gets the accounting key the whole context gave.
    with closing(connect()) as database:
        (raw,) = database.execute(
            "SELECT refs FROM financial_evidence WHERE session_id=? AND call_id='read-on'",
            (_check_session(task),),
        ).fetchone()
        fetched = {
            ref
            for (refs,) in database.execute(
                "SELECT source_refs FROM messages WHERE tool_name='WebFetch' AND task_id=?",
                (task,),
            )
            for ref in read_sources(refs)
        }
    cited = set(read_sources(raw))
    assert cited and cited <= fetched, (cited, fetched)


def test_a_money_check_with_little_to_read_gets_its_whole_context(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    # The brief cuts only a context over its budget: a small check reads what it read before,
    # word for word, and costs what it did.
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": "Confirm the order",
                "text": "Order seven offers $800 for the delivered work.",
                "category": "grow",
                "reason": "An additional order.",
                "estimate": {
                    "amount": 800,
                    "currency": "USD",
                    "basis": "Order seven's delivery fee",
                    "how": "One order × $800 delivery fee",
                    "source": "Order seven",
                },
            },
        )
    )
    fake_openai.reply(
        ToolCall(
            "SubmitFinancialFindings",
            {
                "category": "grow",
                "reason": "The order adds income if delivered.",
                "goal": "Deliver order seven",
                "success_condition": "Accepted delivery earns the fee.",
                "evidence": [{"source": "card", "quote": "Order seven offers $800"}],
                "identity": {"resource": "Order seven", "scope": "delivery fee"},
                "amount": {"unit_amount": "800", "currency": "USD"},
            },
        ),
        isolated=True,
        when=financial_call,
    )
    task = routine_run(rpc)
    settled(rpc, task)
    assessed(rpc, task, fake_openai)
    with closing(connect()) as database:
        (whole,) = database.execute(
            "SELECT content FROM financial_evidence WHERE session_id=? AND call_id='context'",
            (_check_session(task),),
        ).fetchone()
    assert _brief(fake_openai) == whole
    assert saved_results.names(_check_session(task)) == []
