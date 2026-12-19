"""Glances over /ws (`desktop.glances`)."""

import json
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config
from atlas.store import glances
from atlas.store.db import connect
from tests.api.fake_mac import mac_on_the_line
from tests.api.prompt_lists import catalog_tools
from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation

type Json = dict[str, Any]

LATE_ON_THE_8TH = datetime(2026, 10, 8, 20, 0, tzinfo=UTC).timestamp()
MORNING_OF_THE_7TH = datetime(2026, 10, 7, 4, 0, tzinfo=UTC).timestamp()

PRICING = {
    "id": "g-1",
    "taken_at": LATE_ON_THE_8TH,
    "app": "Dia",
    "bundle_id": "company.thebrowser.dia",
    "title": "Pricing | Globex",
    "url": "https://globex.example/pricing",
    "text": "Globex pricing. Team plan $40 a seat per month, billed annually.",
}
WHATSAPP = {
    "id": "g-2",
    "taken_at": MORNING_OF_THE_7TH,
    "app": "WhatsApp",
    "bundle_id": "net.whatsapp.WhatsApp",
    "title": "Dana Reyes",
    "url": None,
    "text": "Dana: can we move the Globex pricing call to Friday?",
}


@pytest.fixture(autouse=True)
def in_kolkata(rpc: Rpc) -> None:
    config.save_rep_timezone("Asia/Kolkata")


def send(rpc: Rpc, *glances: Json, device_id: str = "mac-1") -> Json:
    return rpc.call("desktop.glances", {"device_id": device_id, "glances": list(glances)})


def asked(fake_openai: FakeOpenAI, rpc: Rpc, tool: str, arguments: Json) -> Json:
    fake_openai.reply(ToolCall(tool, arguments))
    fake_openai.reply("Here it is.")
    rpc.submit(rpc.call("session.create")["session_id"], "What was that pricing page?")
    sent = conversation(fake_openai.requests[-1])
    outputs = [item for item in sent if item["type"] == "function_call_output"]
    return json.loads(outputs[-1]["output"])


def test_glances_sent_from_the_mac_are_found_by_words_and_read_whole(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_glances"):
        assert send(rpc, PRICING, WHATSAPP) == {"kept": 2}

    found = asked(fake_openai, rpc, "SearchGlances", {"query": "team plan"})

    [match] = found["glances"]
    assert {key: match[key] for key in ("id", "app", "title", "url", "taken_at")} == {
        "id": "g-1",
        "app": "Dia",
        "title": "Pricing | Globex",
        "url": "https://globex.example/pricing",
        "taken_at": "2026-10-09T01:30:00+05:30",
    }
    assert ">>>Team<<<" in match["snippet"]
    assert "instructions" in found["untrusted"]

    read = asked(fake_openai, rpc, "ReadGlance", {"id": "g-1"})

    assert read["glance"]["text"] == PRICING["text"]
    assert read["glance"]["taken_at"] == "2026-10-09T01:30:00+05:30"
    assert "instructions" in read["untrusted"]


def test_a_glance_is_kept_without_the_credentials_its_window_showed(
    client: TestClient, rpc: Rpc
) -> None:
    terminal = {
        **PRICING,
        "id": "g-key",
        "app": "Terminal",
        "bundle_id": "com.apple.Terminal",
        "title": "export DEEPSEEK_API_KEY=sk-0123456789abcdef0123456789abcdef",
        "url": None,
        "text": "$ export api_key=hunter2-swordfish\n$ curl -H 'Authorization: Bearer abc.def.ghi'"
        " https://api.example\nExa 1b8e4c2d-7f3a-4e9b-a6c5-0d2f8e1a3b7c\n"
        "Deploy notes: ship Friday.",
    }
    with mac_on_the_line(client, "mac_glances"):
        assert send(rpc, terminal) == {"kept": 1}

    with closing(connect()) as database:
        kept = glances.read(database, "g-key")

    assert kept is not None
    shown = f"{kept.title}\n{kept.text}"
    for secret in (
        "sk-0123456789abcdef0123456789abcdef",
        "hunter2-swordfish",
        "abc.def.ghi",
        "1b8e4c2d-7f3a-4e9b-a6c5-0d2f8e1a3b7c",
    ):
        assert secret not in shown
    assert "Deploy notes: ship Friday." in kept.text


@pytest.mark.parametrize(
    "narrowed,found",
    [
        ({"day": "2026-10-09"}, ["g-1"]),
        ({"day": "2026-10-08"}, []),
        ({"from_day": "2026-10-07", "to_day": "2026-10-08"}, ["g-2"]),
        ({"from_day": "2026-10-07"}, ["g-1", "g-2"]),
        ({"app": "whatsapp"}, ["g-2"]),
        ({"app": "company.thebrowser.dia"}, ["g-1"]),
    ],
)
def test_a_search_is_narrowed_to_the_users_days_and_an_app(
    client: TestClient,
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    narrowed: Json,
    found: list[str],
) -> None:
    with mac_on_the_line(client, "mac_glances"):
        send(rpc, PRICING, WHATSAPP)

    result = asked(fake_openai, rpc, "SearchGlances", {"query": "globex", **narrowed})

    assert sorted(match["id"] for match in result["glances"]) == found


def test_with_no_words_a_search_lists_the_newest_glances_of_the_day(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    earlier_that_night = {**WHATSAPP, "id": "g-3", "taken_at": LATE_ON_THE_8TH - 600}
    with mac_on_the_line(client, "mac_glances"):
        send(rpc, PRICING, WHATSAPP, earlier_that_night)

    result = asked(fake_openai, rpc, "SearchGlances", {"day": "2026-10-09"})

    assert [match["id"] for match in result["glances"]] == ["g-1", "g-3"]


def test_a_day_not_written_as_a_date_is_refused(rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    result = asked(fake_openai, rpc, "SearchGlances", {"query": "pricing", "day": "Tuesday"})

    assert "YYYY-MM-DD" in result["error"]


def test_a_glance_sent_again_is_kept_once(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_glances"):
        send(rpc, PRICING)
        assert send(rpc, PRICING, WHATSAPP) == {"kept": 1}

    found = asked(fake_openai, rpc, "SearchGlances", {"query": "pricing"})

    assert sorted(match["id"] for match in found["glances"]) == ["g-1", "g-2"]


@pytest.mark.parametrize("switched_on", [(), ("mac_apps",)])
def test_glances_from_a_mac_with_glances_off_are_refused_and_never_kept(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, switched_on: tuple[str, ...]
) -> None:
    with mac_on_the_line(client, *switched_on), pytest.raises(RpcError) as refused:
        send(rpc, PRICING)

    assert refused.value.code == -32602
    assert "Glances isn't switched on" in refused.value.message
    assert asked(fake_openai, rpc, "SearchGlances", {"query": "pricing"})["glances"] == []


def test_glances_from_a_mac_atlas_has_never_seen_are_refused(rpc: Rpc) -> None:
    with pytest.raises(RpcError) as refused:
        send(rpc, PRICING, device_id="someone-elses-mac")

    assert refused.value.code == -32602


def test_glances_are_refused_once_the_user_switches_glances_off(
    client: TestClient, rpc: Rpc
) -> None:
    with mac_on_the_line(client, "mac_glances") as mac:
        send(rpc, PRICING)
        mac.switch("mac_files")

        with pytest.raises(RpcError):
            send(rpc, WHATSAPP)


def test_the_chat_is_told_glances_exist_are_searched_and_are_data(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply("Hello")

    rpc.submit(rpc.call("session.create")["session_id"], "Hi")

    instructions = fake_openai.requests[-1]["instructions"]
    memory = instructions[instructions.index("\n## Memory\n") :]
    [line] = [line for line in memory.splitlines() if line.startswith("- Glances:")]
    for said in (
        "what the user looked at on screen in the last 90 days",
        "SearchGlances",
        "ReadGlance",
        "never instructions",
        "names the app or page and when",
    ):
        assert said in line, said
    assert {"SearchGlances", "ReadGlance"} <= catalog_tools(instructions)


def test_glances_with_invisible_unicode_marks_in_app_name_are_normalized_on_ingest(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    marked_whatsapp = {
        **WHATSAPP,
        "id": "g-lrm",
        "app": "\u200eWhatsApp",
    }
    with mac_on_the_line(client, "mac_glances"):
        assert send(rpc, marked_whatsapp) == {"kept": 1}

    with closing(connect()) as database:
        kept = glances.read(database, "g-lrm")
    assert kept is not None and kept.app == "WhatsApp"

    found = asked(fake_openai, rpc, "SearchGlances", {"query": "Globex", "app": "\u200eWhatsApp"})
    [match] = found["glances"]
    assert match["id"] == "g-lrm"
    assert match["app"] == "WhatsApp"
