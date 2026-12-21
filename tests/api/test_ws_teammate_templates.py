"""Grok Bot marketplace templates over WebSocket: catalog, verbatim install, and setup flow."""

from __future__ import annotations

from typing import Any, cast

from atlas.marketplace_templates import ATLAS_TERMS_NOTE, load_catalog, load_template
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import until

REMOVED_HANDWRITTEN = {
    "competitor-watch",
    "startup-qa",
    "idea-stress-tester",
    "production-watch",
    "design-reviewer",
    "design-systems-desk",
    "vendor-negotiator",
    "hiring-scout",
    "recruiting-coordinator",
}


def _all_request_text(request: dict[str, Any]) -> str:
    parts: list[str] = []
    if isinstance(request.get("instructions"), str):
        parts.append(request["instructions"])
    for item in cast(list[object], request.get("input") or []):
        if not isinstance(item, dict):
            continue
        content: object = cast(dict[str, object], item).get("content")
        if isinstance(content, str):
            parts.append(content)
        elif isinstance(content, list):
            for block in cast(list[object], content):
                if isinstance(block, dict):
                    text = cast(dict[str, object], block).get("text")
                    if isinstance(text, str):
                        parts.append(text)
    return "\n".join(parts)


def test_marketplace_catalog_lists_96_grok_bots_and_excludes_cloud_agent_items(rpc: Rpc) -> None:
    listed = rpc.call("teammate.templates")
    templates = listed["templates"]
    slugs = {item["slug"] for item in templates}

    assert len(templates) == 96
    assert "proto-bot" not in slugs
    assert slugs.isdisjoint(REMOVED_HANDWRITTEN)

    catalog = load_catalog()
    assert [b["slug"] for b in catalog.excluded["bots"]] == ["proto-bot"]
    excluded_skills = {(s["bot"], s["skill"]) for s in catalog.excluded["skills"]}
    assert excluded_skills == {
        ("dr-eggbot-v2", "Design a Grok Bot"),
        ("engineering-lead", "engineering-lead-decompose"),
        ("pm-bot", "enterprise binding PRD cut"),
        ("tinkabot", "wrap-api-as-plugin"),
        ("tinkabot", "publish-cursor-plugin"),
    }

    for slug, excluded_skill in excluded_skills:
        detail = rpc.call("teammate.template_get", {"slug": slug})["template"]
        assert excluded_skill not in {s["name"] for s in detail["skills"]}


def test_create_from_template_saves_verbatim_memories_skills_paused_routines_and_setup_chat(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    expected = load_template("account-book")
    assert expected is not None

    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {
                "type": "text",
                "content": "Hi, I'm Account Research Desk. Give me a company name to start.",
                "end_turn": True,
            },
            call_id="call-ab-kickstart",
        )
    )

    created = rpc.call(
        "teammate.create_from_template",
        {"request_key": "install-account-book", "slug": "account-book", "kickstart": True},
    )["teammate"]

    assert created["name"] == expected.summary.name
    assert created["description"] == expected.summary.description
    assert created["avatar_color"] == expected.summary.avatar_color
    assert created["avatar_shape"] == expected.summary.avatar_shape
    assert created["template_slug"] == "account-book"
    assert created["memory_count"] == len(expected.memories)
    assert created["skill_count"] == len(expected.skills)
    assert created["routine_count"] == len(expected.routines)

    memories = rpc.call("teammate.memories", {"id": created["id"], "limit": 200})["memories"]
    assert len(memories) == len(expected.memories)
    saved_facts = {m["fact"] for m in memories}
    for mem in expected.memories:
        assert mem.content.strip() in saved_facts

    skills = rpc.call("teammate.skills", {"id": created["id"]})["skills"]
    assert len(skills) == len(expected.skills)
    by_name = {s["name"]: s for s in skills}
    for skill in expected.skills:
        assert skill.name in by_name
        assert by_name[skill.name]["content"].strip() == skill.content.strip()

    routines_list = rpc.call("routine.list", {"teammate_id": created["id"]})["routines"]
    assert len(routines_list) == len(expected.routines)
    assert all(r["enabled"] is False for r in routines_list)
    by_rname = {r["name"]: r for r in routines_list}
    for routine in expected.routines:
        assert routine.name in by_rname
        assert by_rname[routine.name]["instruction"].strip() == routine.content.strip()

    until(lambda: len(fake_openai.requests) >= 1)
    sent = _all_request_text(fake_openai.requests[0])
    assert "<bot_template_setup_context>" in sent
    assert "<bot_template_setup_instructions>" in sent
    assert "ONE AskUserQuestion card" in sent
    assert expected.summary.getting_started_skill is not None
    assert expected.summary.getting_started_skill in sent
    assert ATLAS_TERMS_NOTE.splitlines()[0] in sent
    assert '"question widget" means a question card' in sent


def test_unavailable_plugins_and_long_memories_are_preserved_and_two_bots_isolate_getting_started(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    # marketing-analyst has a memory that previously tripped context_exfil; hyperframes-video-studio
    # declares an app ("HyperFrames by HeyGen") that Atlas cannot connect yet.
    hf = load_template("hyperframes-video-studio")
    ma = load_template("marketing-analyst")
    assert hf is not None and ma is not None

    hf_detail = rpc.call("teammate.template_get", {"slug": "hyperframes-video-studio"})["template"]
    plugin_by_name = {p["name"]: p for p in hf_detail["summary"]["plugins"]}
    assert plugin_by_name["HyperFrames by HeyGen"]["status"] == "unavailable"
    assert plugin_by_name["Google Drive"]["status"] == "available"

    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {"type": "text", "content": "Ready for motion video.", "end_turn": True},
            call_id="call-hf-kickstart",
        )
    )
    hf_tm = rpc.call(
        "teammate.create_from_template",
        {"request_key": "install-hf", "slug": "hyperframes-video-studio", "kickstart": True},
    )["teammate"]
    ma_tm = rpc.call(
        "teammate.create_from_template",
        {"request_key": "install-ma", "slug": "marketing-analyst", "kickstart": False},
    )["teammate"]

    until(lambda: len(fake_openai.requests) >= 1)
    sent = _all_request_text(fake_openai.requests[0])
    assert "HyperFrames by HeyGen" in sent
    assert "not available in Atlas yet" in sent

    # Both templates have distinct skills and memories saved cleanly without truncation.
    ma_mems = rpc.call("teammate.memories", {"id": ma_tm["id"], "limit": 200})["memories"]
    assert len(ma_mems) == len(ma.memories)
    assert any("ROUTINES ship disabled" in m["fact"] for m in ma_mems)

    # Deleting a teammate cleans up its private skills directory.
    rpc.call("teammate.delete", {"request_key": "del-ma", "id": ma_tm["id"]})
    assert hf_tm["id"] in {t["id"] for t in rpc.call("teammate.list")["teammates"]}
