"""The system prompt over /ws: every run says who Atlas is in the chat's words and none reads
SOUL.md, which the engine no longer seeds; the version of the main instructions is stored with
the session, and a session stored with another version has its prompt built again. A chat
offered no SendToUser here (`streaming_chat`), as a card's discussion is, reads the main
instructions, which open with the same Who you are and then how they write."""

from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

import pytest

from atlas.api.app import create_app
from atlas.harness.prompt_fingerprint import fingerprint
from atlas.store import db
from atlas.store.db import connect
from atlas.store.frozen_prompts import (
    freeze_system_prompt,
    freeze_tool_catalog,
    freeze_tools,
    frozen_system_prompt,
    frozen_tool_catalog,
    frozen_tools,
    set_prompt_version,
)
from atlas.store.sessions import JsonObject, find_session
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI, prompt_sent

WHO_ATLAS_IS = "## Who you are\nYou are Atlas, a warm, concise desktop assistant."
A_SOUL = "You are Atlas, Dana's deal desk. Bullet points only.\n"


@contextmanager
def engine(fake_openai: FakeOpenAI) -> Generator[Rpc]:
    with (
        rep_client(create_app(openai=fake_openai.client())) as client,
        client.websocket_connect("/ws") as socket,
    ):
        yield Rpc(socket)


def chat(rpc: Rpc, session: str | None = None) -> str:
    """One message in a chat, `session` or a new one, through its run's end; its session."""
    chatted: str = session or rpc.call("session.create")["session_id"]
    rpc.submit(chatted, "Hi")
    return chatted


def first_prompt(fake_openai: FakeOpenAI) -> str:
    """Chat once and return the system prompt OpenAI received."""
    fake_openai.reply("Hello")
    with engine(fake_openai) as rpc:
        chat(rpc)
    return prompt_sent(fake_openai.requests[-1])


def test_the_engine_no_longer_seeds_a_soul_md(fake_openai: FakeOpenAI, isolated_home: Path) -> None:
    with rep_client(create_app(openai=fake_openai.client())):
        assert not (isolated_home / "SOUL.md").exists()


def test_a_soul_md_left_in_the_profile_is_left_alone_and_never_read(
    fake_openai: FakeOpenAI, isolated_home: Path
) -> None:
    (isolated_home / "SOUL.md").write_text(A_SOUL)

    prompt = first_prompt(fake_openai)

    assert (isolated_home / "SOUL.md").read_text() == A_SOUL
    # The user's chat reads the chat's prompt, whatever it pinned (its run's kind); the main
    # instructions' opening is tests/harness/test_prompt.py's.
    assert "Dana's deal desk" not in prompt and WHO_ATLAS_IS in prompt


def test_the_users_chat_says_who_atlas_is_in_v2s_words(
    fake_openai: FakeOpenAI, isolated_home: Path
) -> None:
    (isolated_home / "SOUL.md").write_text(A_SOUL)
    fake_openai.reply("Hello")

    with engine(fake_openai) as rpc:
        rpc.submit(rpc.call("session.create")["session_id"], "Hi")

    prompt = prompt_sent(fake_openai.requests[-1])
    assert WHO_ATLAS_IS in prompt and "Dana's deal desk" not in prompt


def test_the_session_stores_the_version_its_prompt_was_built_from(
    fake_openai: FakeOpenAI,
) -> None:
    fake_openai.reply("Hello")
    with engine(fake_openai) as rpc:
        session = rpc.call("session.create")["session_id"]
        rpc.submit(session, "Hi")

    with connect() as database:
        stored = find_session(database, session)
    assert stored is not None and stored.prompt_version == fingerprint()


def test_an_unchanged_version_resends_the_frozen_prompt_byte_for_byte(
    fake_openai: FakeOpenAI, isolated_home: Path
) -> None:
    with engine(fake_openai) as rpc:
        session = rpc.call("session.create")["session_id"]
        fake_openai.reply("Hello")
        rpc.submit(session, "Hi")
        (isolated_home / "memories").mkdir(exist_ok=True)
        (isolated_home / "memories" / "MEMORY.md").write_text("- Sells to logistics firms.\n")
        fake_openai.reply("Again")
        rpc.submit(session, "Hi again")

    first, second = (prompt_sent(request) for request in fake_openai.requests)
    assert second == first


@pytest.mark.usefixtures("streaming_chat")
def test_another_version_rebuilds_the_prompt_at_the_next_run(fake_openai: FakeOpenAI) -> None:
    with engine(fake_openai) as rpc:
        fake_openai.reply("Hello")
        session = chat(rpc)
        current = prompt_sent(fake_openai.requests[-1])
        with connect() as database:
            freeze_system_prompt(database, session, "An older prompt.")
            set_prompt_version(database, session, "an-older-version")
        fake_openai.reply("Updated")
        chat(rpc, session)
        with connect() as database:
            stored = find_session(database, session)
            frozen = frozen_system_prompt(database, session)

    assert prompt_sent(fake_openai.requests[-1]) == current == frozen
    assert WHO_ATLAS_IS in current
    assert stored is not None and stored.prompt_version == fingerprint()


def _named_ask_rep(tools: list[JsonObject]) -> list[JsonObject]:
    """A chat's question tool under its oldest name: the migration names it ask_user, which a
    chat now reads as SendToUser's widget."""
    return [{**tool, "name": "ask_rep"} if tool["name"] == "SendToUser" else tool for tool in tools]


def test_a_session_pinned_with_ask_rep_still_offers_the_ask_tool_once_migrated_and_rebuilt(
    fake_openai: FakeOpenAI,
) -> None:
    migration = db.MIGRATIONS / "202610161803_the_ask_tools_are_named_for_the_user.sql"
    with engine(fake_openai) as rpc:
        session = rpc.call("session.create")["session_id"]
        fake_openai.reply("Hello")
        rpc.submit(session, "Hi")
        offered = [tool["name"] for tool in fake_openai.requests[-1]["tools"]]
        with connect() as database:
            freeze_tools(database, session, _named_ask_rep(frozen_tools(database, session)))
            catalog = frozen_tool_catalog(database, session)
            freeze_tool_catalog(database, session, _named_ask_rep(catalog))
            set_prompt_version(database, session, "an-older-version")
            database.executescript(migration.read_text())
        fake_openai.reply("Again")
        rpc.submit(session, "Hi again")

    assert "SendToUser" in offered
    assert [tool["name"] for tool in fake_openai.requests[-1]["tools"]] == offered
