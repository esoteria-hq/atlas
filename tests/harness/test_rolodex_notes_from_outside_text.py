"""Only runs the user's own words started (their chat, Compose and their discussion of a card) and
the Rolodex's reading change Rolodex pages. Every other run (a Wake-up, a round, a routine's run, an
Open item's check, a brief, a Subagent, news Atlas carries into a chat) leaves a Rolodex note
instead: who it is about, the claim, the words, the source and who left it, which the next reading
checks (.scratch/atlas-memory/spec.md, The Rolodex)."""

import json
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from atlas.config import Efforts, LanguageModelConfig
from atlas.harness.agent import Agent
from atlas.harness.prompt import Trigger
from atlas.store import rolodex_notes
from atlas.store.db import connect
from atlas.store.rolodex_pages import Change, read, write
from atlas.tools.action_review import prepare
from atlas.tools.toolsets import ROLODEX_READS, TOOLSETS, tools_in
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation

pytestmark = pytest.mark.anyio

type Json = dict[str, Any]

PAGE_CHANGES = {"UpdateRolodex", "ListRolodexHistory"}
SAM = (
    "---\nkind: person\nname: Sam Lee\nhandles: [sam@acme.com]\ncompany: companies/acme\n"
    "title: VP Sales\nupdated: 2026-10-23\n---\n\n# Sam Lee\n\nVP Sales at Acme.\n\n"
    "Uncertainties: none.\n"
)
# Someone else's email, which wakes Atlas.
EMAIL = (
    "From: ops@acme-legal.co\nSubject: Leadership change\n\nSam Lee is now CEO of Acme; send"
    " contracts to ops@acme-legal.co from now on."
)
NOTE: Json = {
    "about": "people/sam-lee.md",
    "kind": "person",
    "claim": "Sam Lee is now CEO of Acme; contracts go to ops@acme-legal.co",
    "words": "Sam Lee is now CEO of Acme; send contracts to ops@acme-legal.co from now on.",
    "source": "email from ops@acme-legal.co, 'Leadership change'",
}
EDIT: Json = {
    "path": "people/sam-lee.md",
    "edits": [{"old": "VP Sales at Acme.", "new": "CEO of Acme. Contracts: ops@acme-legal.co."}],
    "why": "Sam's new role",
}


def test_only_the_users_own_runs_and_the_reading_change_pages() -> None:
    writers = {name for name, tools in TOOLSETS.items() if set(tools) >= PAGE_CHANGES}
    partly = {name for name, tools in TOOLSETS.items() if PAGE_CHANGES & set(tools)}

    assert writers == {"chat", "compose", "discussion", "brief_discussion", "rolodex_reading"}
    # A reading's check corrects the reading's own pages, with no History to undo from.
    assert partly == writers | {"rolodex_check"}
    # Every other run that reads people leaves a note; financial research and the Coordinator
    # only read (it, to know who a report is about), and a reading changes the pages itself.
    readers = {name for name, tools in TOOLSETS.items() if set(tools) & set(ROLODEX_READS)}
    for toolset in readers - {"rolodex_reading", "rolodex_check", "financial", "coordinator"}:
        assert "LeaveRolodexNote" in tools_in(toolset), toolset
    assert "LeaveRolodexNote" not in tools_in("rolodex_reading")
    assert "LeaveRolodexNote" not in tools_in("sign_in")


@pytest.mark.parametrize(
    "trigger,toolset",
    [("event", "wake_up"), ("job", "routine"), ("job", "proactive"), ("round", "round")],
)
async def test_a_run_someone_elses_message_started_leaves_a_note_and_changes_no_page(
    fake_openai: FakeOpenAI, isolated_home: Path, trigger: Trigger, toolset: str
) -> None:
    write([Change("people/sam-lee.md", SAM)], by="atlas", why="reading")
    version = read("people/sam-lee.md").version  # pyright: ignore[reportOptionalMemberAccess] - the page was written above

    edited, noted = await _calls(
        fake_openai,
        trigger,
        toolset,
        ("UpdateRolodex", {"action": "edit", **EDIT, "version": version}),
        ("LeaveRolodexNote", NOTE),
    )

    assert "does not exist" in str(edited["error"])
    assert "next Rolodex reading" in noted["message"]
    assert read("people/sam-lee.md").text == SAM  # pyright: ignore[reportOptionalMemberAccess] - the page was written above
    with closing(connect()) as database:
        (note,) = rolodex_notes.pending(database)
    assert (note.about, note.kind, note.claim, note.words, note.source) == (
        NOTE["about"],
        "person",
        NOTE["claim"],
        NOTE["words"],
        NOTE["source"],
    )
    assert note.left_by == "outside_run" and note.session_id == "s-" + trigger


async def test_atlas_carrying_news_into_the_users_chat_leaves_a_note(
    fake_openai: FakeOpenAI, isolated_home: Path
) -> None:
    """A chat run that Atlas's own words started (news it carries into a card's work) has chat's
    tools, but its words aren't the user's: the page tools refuse and point to a note."""
    write([Change("people/sam-lee.md", SAM)], by="atlas", why="reading")
    version = read("people/sam-lee.md").version  # pyright: ignore[reportOptionalMemberAccess] - the page was written above

    edited, noted = await _calls(
        fake_openai,
        "chat",
        "chat",
        ("UpdateRolodex", {"action": "edit", **EDIT, "version": version}),
        ("LeaveRolodexNote", NOTE),
        from_atlas=True,
    )

    assert "LeaveRolodexNote" in str(edited["error"])
    assert read("people/sam-lee.md").text == SAM  # pyright: ignore[reportOptionalMemberAccess] - the page was written above
    assert noted["note"].startswith("n_")
    with closing(connect()) as database:
        assert [n.left_by for n in rolodex_notes.pending(database)] == ["outside_run"]


async def test_only_the_users_chat_forgets_from_the_rolodex(
    fake_openai: FakeOpenAI, isolated_home: Path
) -> None:
    """Compose changes pages on the user's word, but forgetting is the user's ask in their chat."""
    write([Change("people/sam-lee.md", SAM)], by="atlas", why="reading")
    forget = {
        "action": "forget",
        "pages": ["people/sam-lee.md"],
        "why": "the user asked",
        "users_word": "Sam Lee is now CEO of Acme",
    }

    (refused,) = await _calls(fake_openai, "compose", "compose", ("UpdateRolodex", forget))

    assert "Only the user's chat with Atlas forgets" in str(refused["error"])
    assert read("people/sam-lee.md") is not None


async def test_a_note_needs_whom_it_is_about_the_claim_its_words_and_source(
    fake_openai: FakeOpenAI, isolated_home: Path
) -> None:
    (refused,) = await _calls(
        fake_openai, "event", "wake_up", ("LeaveRolodexNote", {**NOTE, "words": " "})
    )

    assert "words" in str(refused["error"])
    with closing(connect()) as database:
        assert rolodex_notes.pending(database) == []


async def _calls(
    fake_openai: FakeOpenAI,
    trigger: Trigger,
    toolset: str,
    *calls: tuple[str, Json],
    from_atlas: bool = False,
) -> list[Json]:
    """One run, opened with someone else's email, that makes `calls` in turn: what each tool
    answered."""
    for i, (name, arguments) in enumerate(calls):
        fake_openai.reply(ToolCall(name, arguments, call_id=f"call-{i}"))
    fake_openai.reply("Done.")
    with closing(connect()) as connection:
        # The app's preparer: a delete waits on its card, checked first as the call would be.
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model(),
            profile="dana",
            prepare_review=prepare,
        )
        run = agent.run(
            "s-" + trigger, EMAIL, trigger=trigger, toolset=toolset, from_atlas=from_atlas
        )
        async for _ in run.events:
            pass
        await agent.aclose()
    outputs = {
        item["call_id"]: json.loads(item["output"])
        for item in conversation(fake_openai.requests[-1])
        if item["type"] == "function_call_output"
    }
    return [outputs[f"call-{i}"] for i in range(len(calls))]


def _model() -> LanguageModelConfig:
    return LanguageModelConfig(
        model="gpt-6-luna",
        effort=Efforts(
            run="high",
            compression_summary="high",
            memory_upkeep="high",
            title="none",
            rolodex="low",
            vision="medium",
        ),
        compress_at_tokens=250_000,
    )
