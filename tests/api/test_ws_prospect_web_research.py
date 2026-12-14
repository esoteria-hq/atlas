"""Clay-free web research (`ResearchProspectList`) end-to-end over WebSocket RPC."""

from __future__ import annotations

import asyncio
import json
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

import pytest

from atlas.integrations.tavily import Found
from atlas.memory.store import MemoryStore
from atlas.store.db import connect
from atlas.store.prospects import Prospect, list_rows, make_list
from atlas.tools import prospects_web_research
from atlas.tools.registry import ToolContext
from atlas.tools.tool_context import ServiceContext
from tests.api.apollo_chat import run_tool
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_tavily import KEY, FakeTavily
from tests.fakes.side_calls import is_prospect_research_call

type Json = dict[str, Any]

LIST = "Target accounts"
QUESTION = "Did they raise Series B?"


def _seed_list() -> str:
    people = [
        Prospect(
            name="Alice One",
            title="VP Sales",
            company="Acme Cloud",
            website="acmecloud.io",
        ),
        Prospect(
            name="Alice Two",
            title="Head of RevOps",
            company="Acme Cloud",
            website="acmecloud.io",
        ),
        Prospect(
            name="Bob Beta",
            title="CRO",
            company="Beta Systems",
            website="betasystems.com",
        ),
    ]
    with closing(connect()) as database:
        made = make_list(
            database,
            name=LIST,
            ask="SaaS leaders",
            source="apollo",
            search={},
            people=people,
            session_id=None,
            now=10.0,
        )
    return made.list.id


def test_web_research_deduplicates_companies_writes_cited_signals_and_shows_in_list_rows(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_tavily: FakeTavily,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TAVILY_API_KEY", KEY)
    list_id = _seed_list()
    fake_tavily.found(
        f"Acme Cloud acmecloud.io {QUESTION}",
        Found(
            "Acme Cloud raises $40M Series B",
            "https://technews.example/acme-series-b",
            "Acme Cloud announced a $40M Series B led by Horizon Ventures.",
        ),
    )
    fake_tavily.found(
        f"Beta Systems betasystems.com {QUESTION}",
        Found(
            "Beta Systems overview",
            "https://betasystems.com/about",
            "Bootstrapped since 2021 with no outside institutional funding.",
        ),
    )
    fake_openai.reply(
        json.dumps(
            {
                "answer": "Yes",
                "why": "Raised $40M Series B led by Horizon Ventures.",
                "source": "https://technews.example/acme-series-b",
            }
        ),
        when=lambda body: (
            is_prospect_research_call(body) and "Acme Cloud" in str(body.get("input"))
        ),
    )
    fake_openai.reply(
        json.dumps(
            {
                "answer": "No",
                "why": "Company page states it is bootstrapped with no outside funding.",
                "source": "https://betasystems.com/about",
            }
        ),
        when=lambda body: (
            is_prospect_research_call(body) and "Beta Systems" in str(body.get("input"))
        ),
    )

    result, _ = run_tool(
        fake_openai,
        rpc,
        "ResearchProspectList",
        {"list": list_id, "question": QUESTION},
    )

    assert result["companies_researched"] == 2
    assert result["rows_updated"] == 3
    assert result["remaining_companies"] == 0
    assert len(fake_tavily.requests) == 2

    sheet = rpc.call("prospect_list.rows", {"list_id": list_id, "offset": 0, "limit": 10})
    by_row = {row["row"]: row for row in sheet["rows"]}
    assert by_row[1]["signal"]["question"] == QUESTION
    assert by_row[1]["signal"]["answer"] == "Yes"
    assert by_row[2]["signal"]["answer"] == "Yes"
    assert by_row[3]["signal"]["answer"] == "No"
    assert "Horizon Ventures" in by_row[1]["signal"]["why"]

    with closing(connect()) as database:
        rows = {r.row: r for r in list_rows(database, list_id, kept=True, limit=-1).rows}
    assert rows[1].research is not None
    assert rows[1].research.source == "https://technews.example/acme-series-b"
    assert rows[2].research is not None
    assert rows[2].research.source == "https://technews.example/acme-series-b"
    assert rows[3].research is not None
    assert rows[3].research.source == "https://betasystems.com/about"


def test_web_research_sample_rows_previews_one_company_then_resumes_remaining(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_tavily: FakeTavily,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TAVILY_API_KEY", KEY)
    list_id = _seed_list()
    fake_tavily.found(
        f"Acme Cloud acmecloud.io {QUESTION}",
        Found(
            "Acme Series B",
            "https://acmecloud.io/news",
            "Acme Cloud closed Series B in Q1.",
        ),
    )
    fake_tavily.found(
        f"Beta Systems betasystems.com {QUESTION}",
        Found(
            "Beta Systems",
            "https://betasystems.com",
            "Beta Systems is self-funded.",
        ),
    )
    fake_openai.fallback_reply(
        json.dumps(
            {
                "answer": "Yes",
                "why": "Closed Series B.",
                "source": "https://acmecloud.io/news",
            }
        ),
        when=is_prospect_research_call,
    )

    first, _ = run_tool(
        fake_openai,
        rpc,
        "ResearchProspectList",
        {"list": list_id, "question": QUESTION, "sample_rows": 1},
    )

    assert first["companies_researched"] == 1
    assert first["rows_updated"] == 2
    assert first["remaining_companies"] == 1
    assert len(fake_tavily.requests) == 1

    second, _ = run_tool(
        fake_openai,
        rpc,
        "ResearchProspectList",
        {"list": list_id, "question": QUESTION},
    )

    assert second["companies_researched"] == 1
    assert second["rows_updated"] == 1
    assert second["remaining_companies"] == 0
    assert len(fake_tavily.requests) == 2


def test_web_research_uses_deterministic_snippet_fallback_without_side_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TAVILY_API_KEY", KEY)
    list_id = _seed_list()
    fake_tavily = FakeTavily()
    fake_tavily.found(
        f"Acme Cloud acmecloud.io {QUESTION}",
        Found(
            "Acme Cloud raises Series B",
            "https://acmecloud.io/blog/series-b",
            "Acme Cloud raised $40M Series B to expand enterprise sales.",
        ),
    )

    def now_clock() -> datetime:
        return datetime(2026, 6, 1, 12, 0, tzinfo=UTC)

    with closing(connect()) as database:
        context = ToolContext(
            "sess-fallback",
            MemoryStore(),
            database,
            clock=now_clock,
            services=ServiceContext(web=fake_tavily.client(now_clock), side_ask=None),
        )
        raw = asyncio.run(
            prospects_web_research.research_prospect_list(
                {"list": list_id, "question": QUESTION, "sample_rows": 1},
                context,
            )
        )
        result: Json = json.loads(raw)
        rows = {r.row: r for r in list_rows(database, list_id, kept=True, limit=-1).rows}

    assert result["companies_researched"] == 1
    assert rows[1].research is not None
    assert rows[1].research.source == "https://acmecloud.io/blog/series-b"
    assert "$40M Series B" in rows[1].research.answer
    assert rows[2].research == rows[1].research
    assert rows[3].research is None
