"""What a Rolodex reading reads with its own tools: a file the user handed in, a part at a time from
the line it asks for, and a long page, whose saved whole it is pointed to with the tools it has."""

import json
from contextlib import closing
from typing import Any

import pytest

from atlas.config import Efforts, LanguageModelConfig
from atlas.harness.agent import Agent
from atlas.store import rolodex_uploads
from atlas.store.db import connect
from atlas.store.rolodex_pages import Change, write
from atlas.tools.action_review import prepare
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation

pytestmark = pytest.mark.anyio

type Json = dict[str, Any]

CSV = "Name,Email\n" + "\n".join(f"P{n},p{n}@x.com" for n in range(1, 700)) + "\n"


async def test_an_upload_reads_from_the_line_asked_for_however_the_number_is_written(
    fake_openai: FakeOpenAI,
) -> None:
    upload = rolodex_uploads.save("crm.csv", CSV, kind="csv", continues=False, now=1.0)

    as_text, as_float = await _reading(
        fake_openai,
        ("ReadRolodexUpload", {"upload": upload.id, "from_line": "201", "lines": 2}),
        ("ReadRolodexUpload", {"upload": upload.id, "from_line": 201.0, "lines": 2}),
    )

    for read in (as_text, as_float):
        assert read["lines"] == ["P200,p200@x.com", "P201,p201@x.com"]
        assert read["message"].startswith("Lines 201-202 of 700")


async def test_an_upload_read_past_its_end_says_where_it_ends(fake_openai: FakeOpenAI) -> None:
    upload = rolodex_uploads.save("crm.csv", CSV, kind="csv", continues=False, now=1.0)

    (past,) = await _reading(
        fake_openai, ("ReadRolodexUpload", {"upload": upload.id, "from_line": 5000})
    )

    assert past["lines"] == [] and past["more"] is False
    assert past["message"] == "crm.csv has 700 lines: line 5000 is past its end."


async def test_a_long_pages_saved_whole_is_pointed_to_with_the_readings_own_tools(
    fake_openai: FakeOpenAI,
) -> None:
    body = "\n".join(f"- {n:04} A line about the Northwind pilot, long enough." for n in range(900))
    page = (
        "---\nkind: person\nname: Priya Shah\nhandles: [priya@northwind.com]\n"
        f"updated: 2026-10-23\n---\n\n# Priya Shah\n\n{body}\n\nUncertainties: none.\n"
    )
    write([Change("people/priya-shah.md", page)], by="atlas", why="reading")

    (got,) = await _reading(fake_openai, ("ReadRolodexFile", {"path": "people/priya-shah"}))

    assert got["saved_as"] in got["note"] and "Read with path" in got["note"]
    assert "SearchFiles" not in got["note"]


async def _reading(fake_openai: FakeOpenAI, *calls: tuple[str, Json]) -> list[Json]:
    """One Rolodex reading's run that makes `calls` in turn: what each tool answered."""
    for i, (name, arguments) in enumerate(calls):
        fake_openai.reply(ToolCall(name, arguments, call_id=f"call-{i}"))
    fake_openai.reply("Done.")
    effort = Efforts(
        run="high",
        compression_summary="high",
        memory_upkeep="high",
        title="none",
        rolodex="low",
        vision="medium",
    )
    model = LanguageModelConfig(model="gpt-6-luna", effort=effort, compress_at_tokens=250_000)
    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=model,
            profile="dana",
            prepare_review=prepare,
        )
        run = agent.run("s-reading", "Read the Rolodex", trigger="job", toolset="rolodex_reading")
        async for _ in run.events:
            pass
        await agent.aclose()
    outputs = {
        item["call_id"]: json.loads(item["output"])
        for item in conversation(fake_openai.requests[-1])
        if item["type"] == "function_call_output"
    }
    return [outputs[f"call-{i}"] for i in range(len(calls))]
