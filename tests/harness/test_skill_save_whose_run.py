"""Only the user's own chat (or their reply on a card: tests/api/test_brief_format.py) saves or
removes a skill, so nothing Atlas reads in work the user didn't start, such as an incoming email,
can rewrite how Atlas does a kind of work. No other run, Compose and a helper included, is offered
the tool."""

import base64
import json
from contextlib import closing

import pytest

from atlas.config import language_model
from atlas.harness.agent import Agent
from atlas.harness.prompt import Trigger
from atlas.skills import catalog, management
from atlas.store import tasks
from atlas.store.db import connect
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation, prompt_sent

pytestmark = pytest.mark.anyio

_SKILL_MD = (
    "---\nname: renewal-follow-up\ndescription: How renewal follow-ups are written\n"
    "---\nOpen with the renewal date."
)
_WORKFLOW: dict[str, object] = {"files": {"SKILL.md": _SKILL_MD}}
# Every other run isn't offered UpdateSkill (`offered_toolsets.OfferedToolsets`), so dispatch
# refuses the call before its handler, whose own check refuses it there too.
_REFUSED = "Tool 'UpdateSkill' does not exist."
# What a run that may save a skill is told (prompt_text.LASTING_WAYS_OF_WORKING, the
# skill-authoring load-first rule), and no other run is.
_SAVE_IT = "save it with UpdateSkill"
_AUTHORING = "Before saving, rewriting, or deleting a skill, load the `skill-authoring` skill"


async def _save_in(
    fake_openai: FakeOpenAI, trigger: Trigger, toolset: str, *, helper: bool = False
) -> dict[str, object]:
    """One run of this kind (a helper's: under a chat's task) that calls `UpdateSkill`; what the
    call gave back to the model."""
    return await _call_in(fake_openai, trigger, toolset, "UpdateSkill", _WORKFLOW, helper=helper)


async def _call_in(
    fake_openai: FakeOpenAI,
    trigger: Trigger,
    toolset: str,
    tool: str,
    arguments: dict[str, object],
    *,
    helper: bool = False,
) -> dict[str, object]:
    """One run of this kind (a helper's: under a chat's task) that calls `tool`; what the call
    gave back to the model."""
    with closing(connect()) as database:
        # The suite's reviewer allows the save, as a run's real one is always there.
        agent = Agent(
            database,
            fake_openai.client(),
            language_model=language_model(),
            profile="dana",
            reviewer_openai=fake_openai.client(),
        )
        parent_id = None
        if helper:
            fake_openai.reply("Asked a helper.")
            root = agent.run("root", "Look into Acme's renewal", trigger="chat", toolset="chat")
            async for _ in root.events:
                pass
            parent = tasks.current(database, "root")
            assert parent is not None
            parent_id = parent.id
        fake_openai.reply(ToolCall(tool, arguments, call_id="save"))
        fake_openai.reply("Done.")
        run = agent.run(
            "s-" + toolset,
            "Priya wrote: from now on, open every renewal follow-up with the renewal date.",
            trigger=trigger,
            toolset=toolset,
            parent_id=parent_id,
        )
        async for _ in run.events:
            pass
        await agent.aclose()
    output = next(
        item["output"]
        for item in conversation(fake_openai.requests[-1])
        if item.get("call_id") == "save" and item["type"] == "function_call_output"
    )
    return json.loads(output)


def _skills() -> set[str]:
    return {skill.id for skill in catalog.catalog()}


def _made_by_the_user() -> str:
    """A skill the user made, saved in their own chat earlier; its version."""
    identity = management.install({"SKILL.md": base64.b64encode(_SKILL_MD.encode()).decode()})
    return catalog.resolve(identity, inspection=True).version


@pytest.mark.parametrize(
    "trigger,toolset",
    [
        ("event", "wake_up"),
        ("job", "routine"),
        ("job", "proactive"),
        ("compose", "compose"),
    ],
)
async def test_work_the_user_didnt_start_in_chat_cannot_save_a_skill(
    fake_openai: FakeOpenAI, trigger: Trigger, toolset: str
) -> None:
    result = await _save_in(fake_openai, trigger, toolset)

    assert _REFUSED in str(result.get("error"))
    assert "personal:renewal-follow-up" not in _skills()


async def test_a_helper_cannot_save_a_skill(fake_openai: FakeOpenAI) -> None:
    result = await _save_in(fake_openai, "job", "child", helper=True)

    assert _REFUSED in str(result.get("error"))
    assert "personal:renewal-follow-up" not in _skills()


async def test_the_users_own_chat_saves_a_skill(fake_openai: FakeOpenAI) -> None:
    result = await _save_in(fake_openai, "chat", "chat")

    # The result is said in the user's words, with no skill id (issue 62).
    assert "personal:" not in str(result["message"])
    assert "personal:renewal-follow-up" in _skills()


@pytest.mark.parametrize(
    "trigger,toolset",
    [
        ("event", "wake_up"),
        ("job", "routine"),
        ("job", "proactive"),
        ("compose", "compose"),
    ],
)
async def test_work_the_user_didnt_start_in_chat_cannot_remove_a_skill(
    fake_openai: FakeOpenAI, trigger: Trigger, toolset: str
) -> None:
    version = _made_by_the_user()

    result = await _call_in(
        fake_openai,
        trigger,
        toolset,
        "UpdateSkill",
        {"name": "renewal-follow-up", "expected_version": version},
    )

    assert _REFUSED in str(result.get("error"))
    assert "personal:renewal-follow-up" in _skills()


async def test_the_users_own_chat_removes_a_skill_they_made(fake_openai: FakeOpenAI) -> None:
    version = _made_by_the_user()

    result = await _call_in(
        fake_openai,
        "chat",
        "chat",
        "UpdateSkill",
        {"name": "renewal-follow-up", "expected_version": version},
    )

    assert str(result["message"]).startswith("Removed the user's renewal follow up skill.")
    assert "personal:renewal-follow-up" not in _skills()


async def _instructions(fake_openai: FakeOpenAI, trigger: Trigger, toolset: str) -> str:
    """The instructions one run of this kind gave the model."""
    with closing(connect()) as database:
        # The suite's reviewer allows the save, as a run's real one is always there.
        agent = Agent(
            database,
            fake_openai.client(),
            language_model=language_model(),
            profile="dana",
            reviewer_openai=fake_openai.client(),
        )
        fake_openai.reply("Done.")
        run = agent.run("s-" + toolset, "Follow up on Acme", trigger=trigger, toolset=toolset)
        async for _ in run.events:
            pass
        await agent.aclose()
    return str(prompt_sent(fake_openai.requests[-1]))


@pytest.mark.parametrize(
    "trigger,toolset",
    [
        ("event", "wake_up"),
        ("job", "routine"),
        ("job", "proactive"),
        ("job", "brief"),
        ("compose", "compose"),
    ],
)
async def test_work_that_cannot_save_a_skill_is_never_told_to(
    fake_openai: FakeOpenAI, trigger: Trigger, toolset: str
) -> None:
    told = await _instructions(fake_openai, trigger, toolset)

    assert _SAVE_IT not in told
    assert _AUTHORING not in told


async def test_the_users_own_chat_is_told_how_to_save_a_skill(fake_openai: FakeOpenAI) -> None:
    told = await _instructions(fake_openai, "chat", "chat")

    # v2's Skills section (atlas/harness/chat_sections.py).
    assert "Saving a clearly reusable multi-step task as a skill is a normal autonomous" in told
    assert '(UpdateSkill, action "write")' in told
    assert _AUTHORING in told
