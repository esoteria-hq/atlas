"""The Rolodex's score (evals/rolodex-score/README.md): every made-up user's file holds what its
questions name, the scorer counts a fact said any of its ways and evidence opened through a source
note, a question runs through the engine and is scored, here on the fake model, so the eval is
known to run before a billed run of it, and a changed Rolodex's score is set beside the one
before it with what got worse first."""

import asyncio
import importlib.util
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest

from atlas.integrations import tokens
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation

SUITE = Path(__file__).parents[2] / "evals" / "rolodex-score"

DAN_PAGE = (
    "---\nkind: person\nname: Dan Okafor\nhandles: [dan@acme.com]\nupdated: 2026-11-01\n---\n\n"
    "# Dan Okafor\n\nIT lead at Acme.\n\nUncertainties: none.\n"
)
USER: dict[str, Any] = {
    "id": "tiny",
    "user": {"name": "Maya Iyer", "address": "maya@brightline.io"},
    "people": {"me": "Maya Iyer <maya@brightline.io>", "dan": "Dan Okafor <dan@acme.com>"},
    "threads": [
        {
            "id": "acme-1",
            "subject": "Rollout",
            "messages": [
                {"from": "dan", "to": ["me"], "days_ago": 3, "text": "Dan here, IT lead."},
                {"from": "me", "to": ["dan"], "days_ago": 2, "text": "Thanks Dan."},
            ],
        }
    ],
    "questions": [
        {
            "id": "dan-role",
            "kind": "who",
            "ask": "What does Dan do at Acme?",
            "must": [["it lead"]],
            "evidence": ["acme-1"],
            "about": ["dan@acme.com"],
        }
    ],
}

PRICING_CHAT: dict[str, Any] = {
    "id": "acme-pricing-chat",
    "title": "Acme renewal pricing",
    "days_ago": 12,
    "messages": [
        {"role": "user", "text": "They say the number is too high for three years."},
        {"role": "assistant", "text": "Shall I draft a reply with a multi-year discount?"},
        {"role": "user", "text": "Yes, send it at 40% off."},
    ],
}
PRICING_QUESTION: dict[str, Any] = {
    "id": "acme-discount",
    "kind": "chat title",
    "ask": "What discount did I agree for Acme in one of our chats?",
    "must": [["40%"]],
    "evidence": ["acme-pricing-chat"],
    "about": ["dan@acme.com"],
}


def module(name: str) -> Any:
    specification = importlib.util.spec_from_file_location(
        f"rolodex_score_{name}", SUITE / f"{name}.py"
    )
    assert specification and specification.loader
    loaded = importlib.util.module_from_spec(specification)
    sys.modules[specification.name] = loaded
    specification.loader.exec_module(loaded)
    return loaded


def _page_written(home: Path) -> None:
    """A profile at `home` whose Rolodex holds Dan's page, as a reading would leave it."""
    from contextlib import closing

    from atlas.store.db import connect, migrate
    from atlas.store.rolodex_pages import Change, ensure_folder, write

    with module("run").in_profile(home):
        with closing(connect()) as database:
            migrate(database)
        ensure_folder()
        write([Change("people/dan-okafor.md", DAN_PAGE)], by="atlas", why="test")


def test_every_user_holds_what_its_questions_name() -> None:
    run = module("run")

    users = run.every_user()

    assert users and {user["id"]: run.problems(user) for user in users} == {
        user["id"]: [] for user in users
    }


def test_a_file_naming_a_missing_thread_or_a_comma_number_is_refused() -> None:
    run = module("run")
    broken = {
        **USER,
        "questions": [{**USER["questions"][0], "evidence": ["nope"], "must": [["48,000"]]}],
    }

    assert run.problems(broken) == [
        "dan-role: no thread or chat 'nope'",
        "dan-role: write '48,000' lowercase with no thousands comma",
    ]


def test_a_fact_counts_said_any_of_its_ways_and_a_number_however_grouped() -> None:
    scoring = module("scoring")
    question = {"must": [["48000", "48k"], ["55"]], "must_not": ["36000"]}

    assert scoring.facts_missing(question, "It's now $48,000 for 55 sites.") == []
    assert scoring.facts_missing(question, "About 48K a year.") == [["55"]]
    assert scoring.stale_said(question, "Still $36,000.") == ["36000"]


def test_evidence_opened_counts_a_thread_read_and_a_source_note_naming_it() -> None:
    scoring = module("scoring")
    question = {"evidence": ["acme-1", "acme-2", "acme-3"]}
    asked = scoring.Asked(
        messages=["…"],
        steps=[
            {"name": "ReadEmailThread", "arguments": {"thread_id": "acme-1"}, "output": "{}"},
            {
                "name": "ReadRolodexFile",
                "arguments": {"path": "raw/2026/11/n1.md"},
                "output": "where: gmail acme-2",
            },
            {
                "name": "ReadRolodexFile",
                "arguments": {"path": "people/dan-okafor.md"},
                "output": "touches: acme-3",
            },
        ],
        seconds=1.0,
        usage={},
    )

    assert scoring.evidence_opened(question, asked, {}) == ["acme-1", "acme-2"]
    assert scoring.page_read(asked, ["people/dan-okafor.md"], ["dan@acme.com"])


def test_evidence_opened_counts_a_past_chat_read_or_a_searchs_top_result_but_not_one_listed() -> (
    None
):
    scoring = module("scoring")
    question = {"evidence": ["read", "found", "listed", "below"]}
    chats = {"read": "s-read", "found": "s-found", "listed": "s-listed", "below": "s-below"}
    asked = scoring.Asked(
        messages=["…"],
        steps=[
            {
                "name": "SearchPastChats",
                "arguments": {},
                "output": '{"mode": "browse", "results": [{"session_id": "s-listed"}]}',
            },
            {
                "name": "SearchPastChats",
                "arguments": {"query": "pricing"},
                "output": (
                    '{"mode": "discover", "results":'
                    ' [{"session_id": "s-found"}, {"session_id": "s-below"}]}'
                ),
            },
            {"name": "ReadTranscript", "arguments": {"session_id": "s-read"}, "output": "{}"},
        ],
        seconds=1.0,
        usage={},
    )

    assert scoring.evidence_opened(question, asked, chats) == ["read", "found"]


def test_a_past_chat_with_a_role_the_app_doesnt_keep_or_a_repeated_id_is_refused() -> None:
    run = module("run")
    chat: dict[str, Any] = {"id": "acme-chat", "title": "Acme", "days_ago": 3, "messages": []}
    broken: dict[str, Any] = {
        **USER,
        "chats": [{**chat, "messages": [{"role": "tool", "text": "…"}]}, chat],
    }

    assert run.problems(broken) == [
        "thread and chat ids repeat",
        "acme-chat: no role 'tool'",
    ]


def test_past_chats_written_into_the_profile_are_read_through_the_engine_and_scored(
    tmp_path: Path, fake_openai: FakeOpenAI
) -> None:
    run = module("run")
    user = {**USER, "chats": [PRICING_CHAT], "questions": [PRICING_QUESTION]}
    _page_written(tmp_path)
    run.chats_written(tmp_path, user, "gpt-6-luna", datetime.now(UTC))
    fake_openai.reply(ToolCall("SearchPastChats", {}))
    fake_openai.reply(
        ToolCall("ReadTranscript", {"session_id": run.chat_session(user, "acme-pricing-chat")})
    )
    fake_openai.reply(ToolCall("SendToUser", {"content": "You agreed 40% off.", "end_turn": True}))

    [result] = run.ask(
        tmp_path, user, "gpt-6-luna", FakeGoogle(), openai=fake_openai.client(), tries=1
    )

    assert result["passed"] and result["evidence_opened"] == ["acme-pricing-chat"]
    browse, read = [
        item["output"]
        for item in conversation(fake_openai.requests[-1])
        if item.get("type") == "function_call_output"
    ]
    assert "Acme renewal pricing" in browse and "send it at 40% off" in read


def test_a_question_runs_through_the_engine_and_is_scored(
    tmp_path: Path, fake_openai: FakeOpenAI
) -> None:
    run = module("run")
    _page_written(tmp_path)
    fake_openai.reply(ToolCall("ReadRolodexFile", {"path": "people/dan-okafor.md"}))
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "Dan is Acme's IT lead.", "end_turn": True})
    )

    [result] = run.ask(
        tmp_path, USER, "gpt-6-luna", FakeGoogle(), openai=fake_openai.client(), tries=1
    )

    assert result["passed"] and result["page_read"] and result["used_rolodex"]
    assert result["changed_rolodex"] is False
    assert result["subject_pages"] == ["people/dan-okafor.md"]
    assert (result["try"], result["evidence_recall"], result["tools"]) == (
        1,
        0.0,
        ["ReadRolodexFile", "SendToUser"],
    )


def test_a_run_on_kept_profiles_asks_there_without_filling(
    tmp_path: Path, fake_openai: FakeOpenAI
) -> None:
    run = module("run")
    _page_written(tmp_path / USER["id"])
    fake_openai.reply(ToolCall("ReadRolodexFile", {"path": "people/dan-okafor.md"}))
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "Dan is Acme's IT lead.", "end_turn": True})
    )

    done = run.run_user(USER, "gpt-6-luna", openai=fake_openai.client(), tries=1, filled=tmp_path)

    assert done["fill"] == {"reused": USER["id"]}
    assert [result["passed"] for result in done["results"]] == [True]


def test_a_kept_profile_stays_signed_in_to_a_new_fake_google(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = module("run")
    monkeypatch.delenv("ATLAS_VAULT_KEY")
    with run.in_profile(tmp_path):
        tokens.write_private(
            tmp_path / "credentials" / "google.json", {"refresh_token": "google-refresh-1"}
        )
    google = FakeGoogle()

    run.signed_in_again(tmp_path, google, "maya@brightline.io")

    refreshed = asyncio.run(
        httpx.AsyncClient(transport=google).post(
            "https://oauth2.googleapis.com/token",
            data={"grant_type": "refresh_token", "refresh_token": "google-refresh-1"},
        )
    )
    assert refreshed.status_code == 200


def test_the_page_check_judges_the_lines_pages_state_and_counts_what_mail_doesnt_back(
    tmp_path: Path, fake_openai: FakeOpenAI
) -> None:
    check = module("page_check")
    (tmp_path / "people").mkdir()
    (tmp_path / "people" / "dan-okafor.md").write_text(
        "---\nkind: person\nname: Dan Okafor\n---\n\n# Dan Okafor\n\n"
        "- Dan is the IT lead at [[companies/acme|Acme]] and owns the WMS rollout.\n"
        "- Dan trialed Shiftwise at two sites because SSO logged the night shift out.\n\n"
        "Uncertainties: none.\n\n## Touches from mail and calendar\n\n"
        "- 2026-10-01 · email · “Rollout check-in” · 2 messages, last from Dan Okafor\n"
    )
    fake_openai.reply(
        '{"verdicts": [{"n": 1, "verdict": "supported", "why": "his email"},'
        ' {"n": 2, "verdict": "contradicted", "why": "three sites"}]}'
    )

    sample = sorted(check.claims(tmp_path, "maya"), key=lambda claim: claim.line)
    rows = asyncio.run(
        check.judged(fake_openai.client(), "gpt-6-luna", USER, sample, date(2026, 11, 26))
    )

    assert [claim.line for claim in sample] == [
        "Dan is the IT lead at Acme and owns the WMS rollout.",
        "Dan trialed Shiftwise at two sites because SSO logged the night shift out.",
    ]
    assert [row["verdict"] for row in rows] == ["supported", "contradicted"]
    assert check.counted(rows)["not_backed"] == 0.5
    asked = str(fake_openai.requests[-1])
    assert "Today is Thu 26 Nov 2026" in asked, "the run's day, not this computer's"
    assert "Mon 23 Nov 2026:\\nDan here, IT lead." in asked


def _case(question: str, passed: bool, kind: str = "changed") -> dict[str, Any]:
    return {
        "user": "maya",
        "id": question,
        "kind": kind,
        "ask": f"{question}?",
        "passed": passed,
        "missing": [] if passed else [["48000"]],
        "answer": "…",
        "evidence_recall": 1.0 if passed else 0.0,
        "reached_evidence": passed,
        "page_read": passed,
        "tool_calls": 2,
        "seconds": 5.0,
        "input_tokens": 1000,
        "cost_usd": 0.01,
    }


def test_a_change_is_set_beside_the_score_before_it_with_what_got_worse_first() -> None:
    compare = module("compare")
    before = {
        "commit": "aaa",
        "cases": [
            _case("amount", True),
            _case("amount", True),
            _case("route", False, "introduction"),
            _case("route", False, "introduction"),
            _case("budget", True, "old detail"),
            _case("budget", False, "old detail"),
            _case("gone", True),
        ],
        "fills": [{"user": "maya", "pages": ["people/a.md"], "cost_usd": 0.04, "seconds": 9}],
    }
    after = {
        "commit": "bbb",
        "cases": [
            _case("amount", False),
            _case("amount", False),
            _case("route", True, "introduction"),
            _case("route", True, "introduction"),
            _case("budget", True, "old detail"),
            _case("budget", True, "old detail"),
            _case("new", True),
        ],
        "fills": [
            {"user": "maya", "pages": ["people/a.md", "deals/x.md"], "cost_usd": 0.05, "seconds": 8}
        ],
    }

    found = compare.compare(before, after)

    assert [row["id"] for row in found["worse"]] == ["amount"]
    assert [row["id"] for row in found["better"]] == ["route"]
    assert [row["id"] for row in found["unsteady"]] == ["budget"]
    assert (found["questions"], found["only_before"], found["only_after"]) == (
        3,
        ["maya/gone"],
        ["maya/new"],
    )
    assert found["fills"][0]["pages_after"] == {"deals": 1, "people": 1}
    text = compare.lines(found)
    assert text.index("Worse") < text.index("Better") < text.index("Every question")
    assert "right answers: 50% -> 67%  better" in text
