"""The Rolodex's score (evals/rolodex-score/README.md), run here on the fake model so the eval is
known to run before a billed run."""

import asyncio
import importlib.util
import json
import sys
import time
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from atlas import config, paths
from atlas.api.app import create_app as real_create_app
from atlas.api.event_buffers import EventBuffers
from atlas.integrations import tokens
from evals.scorecard import ingest_report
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


def _multi_batch_user(count: int = 10) -> dict[str, Any]:
    people: dict[str, str] = {"me": "Maya Iyer <maya@brightline.io>"}
    threads: list[dict[str, Any]] = []
    for i in range(count):
        key = f"p{i}"
        people[key] = f"Person {i} <p{i}@acme{i}.com>"
        threads.append(
            {
                "id": f"t-{i}",
                "subject": f"Rollout {i}",
                "messages": [
                    {"from": key, "to": ["me"], "days_ago": 3 + i, "text": f"Person {i} here."},
                    {"from": "me", "to": [key], "days_ago": 2 + i, "text": f"Thanks Person {i}."},
                ],
            }
        )
    return {
        "id": "two-batch",
        "user": {"name": "Maya Iyer", "address": "maya@brightline.io"},
        "people": people,
        "threads": threads,
        "questions": [
            {
                "id": "q0",
                "kind": "who",
                "ask": "Who is Person 0?",
                "must": [["person 0"]],
                "evidence": ["t-0"],
                "about": ["p0@acme0.com"],
            },
            {
                "id": "q1",
                "kind": "who",
                "ask": "Who is Person 1?",
                "must": [["person 1"]],
                "evidence": ["t-1"],
                "about": ["p1@acme1.com"],
            },
        ],
    }


def _page_entries(indices: range) -> list[dict[str, str]]:
    return [
        {
            "path": f"people/person-{i}.md",
            "text": (
                f"---\nkind: person\nname: Person {i}\nhandles: [p{i}@acme{i}.com]\n"
                f"updated: 2026-12-14\n---\n\n# Person {i}\n\nWorks at Acme {i}.\n\n"
                "Uncertainties: none.\n"
            ),
        }
        for i in indices
    ]


def test_fill_advances_across_multiple_batches_promptly_without_stalling(
    tmp_path: Path, fake_openai: FakeOpenAI
) -> None:
    run = module("run")
    user = _multi_batch_user(10)
    fake_openai.reply(
        ToolCall(
            "UpdateRolodex",
            {"action": "write", "files": _page_entries(range(8)), "why": "batch 1"},
        )
    )
    fake_openai.reply("Batch 1 done.")
    fake_openai.reply("Check 1 ok.")
    fake_openai.reply(
        ToolCall(
            "UpdateRolodex",
            {"action": "write", "files": _page_entries(range(8, 10)), "why": "batch 2"},
        )
    )
    fake_openai.reply("Batch 2 done.")
    fake_openai.reply("Check 2 ok.")

    now = datetime.now(UTC)
    google = run.google_of(user, now)
    started = time.monotonic()
    made = run.fill(
        tmp_path / "two-batch",
        user,
        "gpt-6-luna",
        google,
        openai=fake_openai.client(),
        within=15.0,
    )
    elapsed = time.monotonic() - started

    assert made.done is True
    assert len(made.pages) == 10
    assert elapsed < 12.0


def test_fill_exits_promptly_when_reading_makes_no_progress(
    tmp_path: Path, fake_openai: FakeOpenAI
) -> None:
    run = module("run")
    fake_openai.reply("Nothing written this pass.")
    now = datetime.now(UTC)
    google = run.google_of(USER, now)

    started = time.monotonic()
    made = run.fill(
        tmp_path / "stalled",
        USER,
        "gpt-6-luna",
        google,
        openai=fake_openai.client(),
        within=25.0,
    )
    elapsed = time.monotonic() - started

    assert made.done is False
    assert elapsed < 10.0


class _DisconnectFirstSocket:
    def __init__(self, app: ASGIApp) -> None:
        self._app = app
        self.ws_connections = 0
        self.closed_codes: list[int] = []

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "websocket":
            await self._app(scope, receive, send)
            return
        self.ws_connections += 1
        conn_index = self.ws_connections
        prompt_accepted = False
        stalled_once = False

        async def wrapped_send(message: Message) -> None:
            nonlocal prompt_accepted, stalled_once
            text = str(message.get("text", ""))
            if message["type"] == "websocket.close":
                self.closed_codes.append(int(message.get("code", 1000)))
            elif (
                conn_index == 1
                and message["type"] == "websocket.send"
                and '"status":"streaming"' in text
            ):
                prompt_accepted = True
            elif (
                conn_index == 1
                and prompt_accepted
                and not stalled_once
                and message["type"] == "websocket.send"
                and '"method":"event"' in text
            ):
                stalled_once = True
                await asyncio.sleep(0.25)
            await send(message)

        await self._app(scope, receive, wrapped_send)


def test_ask_reconnects_and_replays_after_websocket_1013(
    tmp_path: Path, fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = module("run")
    _page_written(tmp_path)
    fake_openai.reply(ToolCall("ReadRolodexFile", {"path": "people/dan-okafor.md"}))
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "Dan is Acme's IT lead.", "end_turn": True})
    )
    wrappers: list[_DisconnectFirstSocket] = []

    def create_small_outbox_app(*args: Any, **kwargs: Any) -> Any:
        kwargs["event_buffers"] = EventBuffers(outbox_events=1, replay_events=1)
        wrapper = _DisconnectFirstSocket(real_create_app(*args, **kwargs))
        wrappers.append(wrapper)
        return wrapper

    monkeypatch.setattr("atlas.api.app.create_app", create_small_outbox_app)

    [result] = run.ask(
        tmp_path, USER, "gpt-6-luna", FakeGoogle(), openai=fake_openai.client(), tries=1
    )

    assert result["passed"] is True
    assert result["answer"] == "Dan is Acme's IT lead."
    assert wrappers[0].ws_connections >= 2
    assert 1013 in wrappers[0].closed_codes


def test_pages_checked_runs_with_task_models_file(
    tmp_path: Path, fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = module("run")
    _page_written(tmp_path)
    seen_model: list[str] = []
    fake_openai.reply('{"verdicts": [{"n": 1, "verdict": "supported", "why": "email"}]}')

    def inspect_client(model: str) -> Any:
        seen_model.append(config.language_model().model)
        assert paths.models_file().parent == tmp_path
        return fake_openai.client()

    monkeypatch.setattr("atlas.harness.openai_transport.client_from_config", inspect_client)

    checked = run.pages_checked(tmp_path, USER, "gpt-5.6-luna", None, datetime.now(UTC))

    assert seen_model == ["gpt-5.6-luna"]
    assert checked["lines"] >= 0


def test_main_respects_user_and_limit_and_writes_scorecard_compatible_report(
    tmp_path: Path, fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = module("run")
    user_a = _multi_batch_user(2)
    user_b = {**_multi_batch_user(2), "id": "other-user"}
    filled_dir = tmp_path / "filled"
    _page_written(filled_dir / user_a["id"])
    _page_written(filled_dir / user_b["id"])
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "Person 0 is at Acme 0.", "end_turn": True})
    )
    monkeypatch.setattr(run, "HERE", tmp_path)
    monkeypatch.setattr(run, "_scoring", lambda: module("scoring"))
    monkeypatch.setattr(run, "every_user", lambda: [user_a, user_b])
    real_run_user = run.run_user

    def run_user_fake(user: dict[str, Any], model: str, **kwargs: Any) -> dict[str, Any]:
        return real_run_user(user, model, openai=fake_openai.client(), **kwargs)

    monkeypatch.setattr(run, "run_user", run_user_fake)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "run.py",
            "--model",
            "gpt-6-luna",
            "--user",
            "two-batch.json",
            "--limit",
            "1",
            "--tries",
            "1",
            "--filled",
            str(filled_dir),
            "--no-page-check",
            "--label",
            "smoke",
        ],
    )

    run.main()

    [report_path] = list((tmp_path / "results").glob("*.json"))
    report = json.loads(report_path.read_text())
    assert len(report["cases"]) == 1
    assert report["cases"][0]["user"] == "two-batch"
    assert report["cases"][0]["id"] == "q0"
    metrics = ingest_report("rolodex_score", report_path)
    assert (metrics.tasks, metrics.runs, metrics.pass_rate) == (1, 1, 1.0)


def test_fill_retries_after_partial_no_progress_batch_and_completes(
    tmp_path: Path, fake_openai: FakeOpenAI
) -> None:
    run = module("run")
    fake_openai.reply(
        ToolCall(
            "UpdateRolodex",
            {
                "action": "log",
                "kind": "first fill",
                "what": "google maya@brightline.io: Dan Okafor read; page still to write",
            },
        )
    )
    fake_openai.reply("Read Dan's thread; will write his page on the next batch.")
    fake_openai.reply(
        ToolCall(
            "UpdateRolodex",
            {
                "action": "write",
                "files": [
                    {
                        "path": "people/dan-okafor.md",
                        "text": (
                            "---\nkind: person\nname: Dan Okafor\nhandles: [dan@acme.com]\n"
                            "updated: 2026-12-14\n---\n\n# Dan Okafor\n\nIT lead at Acme.\n\n"
                            "Uncertainties: none.\n"
                        ),
                    }
                ],
                "why": "second batch wrote Dan's page",
            },
        )
    )
    fake_openai.reply("Wrote Dan Okafor's page.")
    fake_openai.reply("Check ok.")
    now = datetime.now(UTC)
    google = run.google_of(USER, now)

    started = time.monotonic()
    made = run.fill(
        tmp_path / "retry-fill",
        USER,
        "gpt-6-luna",
        google,
        openai=fake_openai.client(),
        within=20.0,
    )
    elapsed = time.monotonic() - started

    assert made.done is True
    assert "people/dan-okafor.md" in made.pages
    assert elapsed < 12.0


def test_ask_waits_for_delegated_child_task_before_settling(
    tmp_path: Path, fake_openai: FakeOpenAI
) -> None:
    run = module("run")
    _page_written(tmp_path)
    replies = iter(
        [
            (
                ToolCall("SendToUser", {"content": "Checking Dan's role for you now."}),
                ToolCall(
                    "Task",
                    {
                        "subagent_type": "executor",
                        "description": "Look up Dan Okafor's role in the Rolodex",
                        "prompt": "Read people/dan-okafor.md and report Dan's role.",
                    },
                ),
            ),
            (ToolCall("ReadRolodexFile", {"path": "people/dan-okafor.md"}),),
            ("Dan Okafor is the IT lead at Acme.",),
            (
                ToolCall(
                    "SendToUser",
                    {"content": "Dan Okafor is Acme's IT lead.", "end_turn": True},
                ),
            ),
        ]
    )
    call_index = 0

    def scripted(_body: dict[str, Any]) -> tuple[Any, ...]:
        nonlocal call_index
        call_index += 1
        if call_index == 2:
            time.sleep(0.45)
        return next(replies)

    fake_openai.play(scripted)

    [result] = run.ask(
        tmp_path, USER, "gpt-6-luna", FakeGoogle(), openai=fake_openai.client(), tries=1
    )

    assert result["passed"] is True
    assert "IT lead" in result["answer"]


def test_settled_keeps_waiting_while_task_waits_on_children() -> None:
    session_mod = module("session")

    class _StubRpc:
        def __init__(self) -> None:
            self.polls = 0

        def received(self) -> list[dict[str, Any]]:
            if self.polls == 0:
                return [
                    {
                        "session_id": "s1",
                        "seq": 1,
                        "type": "message.sent",
                        "payload": {"content": "Checking your email now."},
                    },
                    {"session_id": "s1", "seq": 2, "type": "message.complete", "payload": {}},
                ]
            if self.polls == 4:
                return [
                    {
                        "session_id": "s1",
                        "seq": 3,
                        "type": "message.sent",
                        "payload": {"content": "Dan Okafor is Acme's IT lead."},
                    },
                    {"session_id": "s1", "seq": 4, "type": "message.complete", "payload": {}},
                ]
            return []

        def call(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
            assert method == "task.list"
            self.polls += 1
            if self.polls <= 4:
                return {"tasks": [{"id": "t1", "status": "waiting", "wait_reason": "children"}]}
            return {"tasks": [{"id": "t1", "status": "completed", "wait_reason": None}]}

    class _StubClient:
        def __init__(self) -> None:
            self.rpc = _StubRpc()

    events, truncated = session_mod.settled(_StubClient(), "s1", epoch="e1", every=0.01)

    assert truncated is False
    texts = [e["payload"]["content"] for e in events if e["type"] == "message.sent"]
    assert texts == ["Checking your email now.", "Dan Okafor is Acme's IT lead."]
