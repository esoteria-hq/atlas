"""A chat keeps what the user tells it where it belongs (.scratch/atlas-harness-v2/issues/20): the
model is told where each thing goes, a word about a colleague changes their Rolodex page and not
memory, and a lasting change to the morning brief is the user's own version of its skill
(docs/adr/2026-11-04-a-lasting-change-is-the-users-own-skill.md)."""

from pathlib import Path

from atlas.store.rolodex_pages import read
from tests.api.memory_calls import lines_on_disk
from tests.api.rpc import Json, Rpc
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, prompt_sent

COLLEAGUE = "Meera Rao is my colleague, she runs our solutions engineering team"
MEERA_PAGE = (
    "---\nkind: person\nname: Meera Rao\nupdated: 2026-10-09\n---\n\n"
    "# Meera Rao\n\n"
    "Runs the user's solutions engineering team. **You said** (2026-10-09): Meera Rao is my "
    "colleague.\n\n"
    "Uncertainties: her title, which no source gives.\n"
)
DEAL_SIZE = "Include each deal's size."


def test_a_word_about_a_colleague_changes_their_rolodex_page_and_not_memory(
    rpc: Rpc, fake_openai: FakeOpenAI, isolated_home: Path
) -> None:
    fake_openai.reply(
        ToolCall(
            "UpdateRolodex",
            {
                "action": "write",
                "files": [{"path": "people/meera-rao.md", "text": MEERA_PAGE}],
                "why": "the user's word",
                "users_word": "Meera Rao is my colleague",
            },
        )
    )
    fake_openai.reply("Noted: Meera runs your solutions engineering team.")
    chat = rpc.call("session.create")["session_id"]

    rpc.submit(chat, COLLEAGUE)

    instructions = prompt_sent(fake_openai.requests[0])
    assert "Facts about other people and companies go to the Rolodex, not memory." in _section(
        instructions, "Memory"
    )
    assert "UpdateRolodex and give their words as users_word" in _section(
        instructions, "People and companies"
    )
    page = read("people/meera-rao.md")
    assert page is not None and "Runs the user's solutions engineering team" in page.text
    assert lines_on_disk(isolated_home, "USER.md") == []
    assert lines_on_disk(isolated_home, "MEMORY.md") == []


def test_always_include_deal_size_in_my_morning_brief_saves_the_users_own_morning_brief(
    rpc: Rpc, fake_openai: FakeOpenAI, isolated_home: Path
) -> None:
    fake_openai.reply(
        ToolCall(
            "UpdateSkill",
            {
                "action": "write",
                "name": "morning-brief",
                "description": "Use when the morning brief routine runs.",
                "body": f"# Morning brief\n\n{DEAL_SIZE}",
            },
        )
    )
    fake_openai.reply("Saved: your morning brief will show each deal's size.")
    chat = rpc.call("session.create")["session_id"]

    rpc.submit(chat, "Always include deal size in my morning brief")

    where_things_go = _section(prompt_sent(fake_openai.requests[0]), "Where things go")
    assert "the user's own version of the skill that does that work" in where_things_go
    assert "the built-in briefs included" in where_things_go
    assert "brief note" not in where_things_go
    assert DEAL_SIZE in rpc.call("skill.read", {"id": "personal:morning-brief"})["content"]
    assert _brief_points(rpc) == []
    assert lines_on_disk(isolated_home, "MEMORY.md") == []


def _section(instructions: str, heading: str) -> str:
    return instructions.split(f"\n## {heading}\n", 1)[1].split("\n\n", 1)[0]


def _brief_points(rpc: Rpc) -> list[Json]:
    """What "What Atlas knows" lists about the user's briefs."""
    return [p for p in rpc.call("memory.overview")["points"] if p["group"] == "briefs"]
