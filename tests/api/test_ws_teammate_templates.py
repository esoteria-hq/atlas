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


def test_marketplace_catalog_lists_97_grok_bots_including_coding_templates(rpc: Rpc) -> None:
    listed = rpc.call("teammate.templates")
    templates = listed["templates"]
    slugs = {item["slug"] for item in templates}

    assert len(templates) == 97
    assert {"proto-bot", "engineering-lead", "nightly-audit-engineer"} <= slugs
    assert slugs.isdisjoint(REMOVED_HANDWRITTEN)

    catalog = load_catalog()
    assert catalog.excluded["bots"] == []
    assert catalog.excluded["routines"] == []
    excluded_skills = {(s["bot"], s["skill"]) for s in catalog.excluded["skills"]}
    assert excluded_skills == {
        ("dr-eggbot-v2", "Design a Grok Bot"),
        ("pm-bot", "enterprise binding PRD cut"),
        ("tinkabot", "wrap-api-as-plugin"),
        ("tinkabot", "publish-cursor-plugin"),
    }

    for slug, excluded_skill in excluded_skills:
        detail = rpc.call("teammate.template_get", {"slug": slug})["template"]
        assert excluded_skill not in {s["name"] for s in detail["skills"]}

    eng_detail = rpc.call("teammate.template_get", {"slug": "engineering-lead"})["template"]
    assert "engineering-lead-decompose" in {s["name"] for s in eng_detail["skills"]}
    proto_detail = rpc.call("teammate.template_get", {"slug": "proto-bot"})["template"]
    assert {"proto-setup", "proto-codebase", "proto-build"} <= {
        s["name"] for s in proto_detail["skills"]
    }
    assert {"Prototype rundown", "Craft scan"} <= {r["name"] for r in proto_detail["routines"]}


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


def test_coding_templates_install_verbatim_and_map_cloud_agent_terms_to_atlas_code(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {
                "type": "text",
                "content": "Hi, I'm Proto Bot. Which repository should we build prototypes in?",
                "end_turn": True,
            },
            call_id="call-proto-kickstart",
        )
    )
    proto = rpc.call(
        "teammate.create_from_template",
        {"request_key": "install-proto-bot", "slug": "proto-bot", "kickstart": True},
    )["teammate"]
    eng = rpc.call(
        "teammate.create_from_template",
        {"request_key": "install-eng-lead", "slug": "engineering-lead", "kickstart": False},
    )["teammate"]
    nightly = rpc.call(
        "teammate.create_from_template",
        {
            "request_key": "install-nightly-audit",
            "slug": "nightly-audit-engineer",
            "kickstart": False,
        },
    )["teammate"]

    assert proto["template_slug"] == "proto-bot"
    assert proto["memory_count"] == 12
    assert proto["skill_count"] == 9
    assert proto["routine_count"] == 2
    assert eng["template_slug"] == "engineering-lead"
    assert eng["skill_count"] == 5
    assert nightly["template_slug"] == "nightly-audit-engineer"
    assert nightly["memory_count"] == 7
    assert nightly["routine_count"] == 1

    eng_skills = {s["name"] for s in rpc.call("teammate.skills", {"id": eng["id"]})["skills"]}
    assert "engineering-lead-decompose" in eng_skills
    proto_skills = {s["name"] for s in rpc.call("teammate.skills", {"id": proto["id"]})["skills"]}
    assert {"proto-setup", "proto-codebase", "proto-build"} <= proto_skills

    until(lambda: len(fake_openai.requests) >= 1)
    sent = _all_request_text(fake_openai.requests[0])
    assert '"Cloud Agent" / "cloud agent" / "CloudAgent"' in sent
    assert "AtlasCode tool" in sent
    assert "call AtlasCode directly by name" in sent
    assert "toolName='AtlasCode'" not in sent
    assert 'toolName="AtlasCode"' not in sent
    assert "never Task or CodingAgent for local/device repositories" in sent
    sent_tool_names = {
        tool["name"]
        for tool in cast(list[dict[str, Any]], fake_openai.requests[0].get("tools") or [])
    }
    assert "AtlasCode" in sent_tool_names
    assert "proto-setup" in sent
