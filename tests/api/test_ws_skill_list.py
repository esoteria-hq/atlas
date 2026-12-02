"""The prompt's skill list: Grok Bot's opening line, one line per skill, held to `LIST_SHARE`
of the run model's context window, built-in skills always listed, Subagent-only skills for
Subagents."""

import math
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest
import yaml

from atlas import paths
from atlas.tools import description_cut
from atlas.tools.instruction_parts import LIST_SHARE, SHORTENED
from tests.api.prompt_lists import skill_list
from tests.api.rpc import Json, Rpc
from tests.api.tool_runs import run_tool, skill_names
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, prompt_sent, task_note
from tests.skills.import_checks import template_skills

OPENING = (
    "When a skill below fits the task, load it with Skill before acting on the task; "
    "do not just mention it."
)
YOUR_SKILLS = (
    "Your skills, one per line as name: when to use it. A skill that shares its name with "
    "another is listed by its id."
)
OMITTED = "Additional skills omitted; search with Skill(query=…)"
# A context window whose share holds every bundled skill's line whole and a few hundred of the
# user's: a smaller one shortens the bundled descriptions too (the suite's model holds about 41K
# characters).
ROOMY = 3_000_000


def _personal(home: Path, name: str, description: str, *, front: str = "") -> None:
    root = home / "skills" / name
    root.mkdir(parents=True)
    (root / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: {description}\n{front}---\nFollow {name}."
    )


def _chat(rpc: Rpc, fake_openai: FakeOpenAI) -> str:
    """The instructions a new chat's first request carried."""
    fake_openai.reply("Ready.")
    asked = len(fake_openai.requests)
    rpc.submit(rpc.call("session.create")["session_id"], "Prepare a proposal")
    assert len(fake_openai.requests) > asked, "the chat's request never reached the model"
    return prompt_sent(fake_openai.requests[asked])


def _subagent(body: Json) -> bool:
    return "Your assignment:" in prompt_sent(body)


def _section(instructions: str) -> str:
    return skill_list(instructions)


def _lines(instructions: str) -> list[str]:
    return [line for line in _section(instructions).splitlines() if line.startswith("- ")]


def test_the_list_opens_with_groks_line_and_gives_each_skill_one_line(
    isolated_home: Path, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    _personal(isolated_home, "proposal", "Write an  Acme\n  proposal")

    section = _section(_chat(rpc, fake_openai))

    # A chat's <agent_skills> is Grok Bot's two lines, then the list.
    assert section.startswith(f"<agent_skills>\n{OPENING}\n\n{YOUR_SKILLS}\n- ")
    assert "- proposal: Write an Acme proposal" in section.splitlines()


def test_a_long_description_is_listed_whole_while_the_list_fits(
    isolated_home: Path, rpc: Rpc, fake_openai: FakeOpenAI, window: Callable[[int], None]
) -> None:
    # Grok Bot lists each description whole; only the budget shortens one.
    window(ROOMY)
    description = "Use when the user asks for a proposal. " + "Then check the pricing table. " * 40
    _personal(isolated_home, "proposal", description)

    lines = _lines(_chat(rpc, fake_openai))

    assert f"- proposal: {' '.join(description.split())}" in lines


def test_300_personal_skills_the_budget_holds_are_every_one_listed(
    isolated_home: Path, rpc: Rpc, fake_openai: FakeOpenAI, window: Callable[[int], None]
) -> None:
    window(ROOMY)
    built_in = _lines(_chat(rpc, fake_openai))
    for number in range(300):
        _personal(isolated_home, f"my-way-{number:03}", "How I like this done.")

    instructions = _chat(rpc, fake_openai)

    listed = _lines(instructions)
    assert set(built_in) <= set(listed)
    assert {f"- my-way-{n:03}: How I like this done." for n in range(300)} <= set(listed)
    assert OMITTED not in _section(instructions)


def test_with_300_personal_skills_past_the_budget_every_built_in_is_still_listed_and_loads(
    isolated_home: Path, rpc: Rpc, fake_openai: FakeOpenAI, window: Callable[[int], None]
) -> None:
    built_in = [line.split(": ", 1)[0] for line in _lines(_chat(rpc, fake_openai))]
    for number in range(300):
        _personal(isolated_home, f"my-way-{number:03}", "How I like this done.")
    names = [line.split(": ", 1)[0] for line in _lines(_chat(rpc, fake_openai))]
    # A window whose share holds 500 characters fewer than every listed skill's name (at four
    # characters a token; `_cut_windows`).
    window(_window(sum(len(name) + 1 for name in names) - 500))

    instructions = _chat(rpc, fake_openai)

    listed = _lines(instructions)
    assert set(built_in) <= set(listed)
    assert OMITTED in _section(instructions)
    left_out = next(f"my-way-{n:03}" for n in range(300) if f"- my-way-{n:03}" not in listed)
    for name in [built_in[-1][2:].split(":", 1)[0], left_out]:
        loaded = run_tool(fake_openai, rpc, "Skill", {"name": name}).result
        assert loaded["name"] == name, loaded
    # A skill cut from the list for space is still found by search, as OMITTED says.
    found = run_tool(fake_openai, rpc, "Skill", {"query": left_out}).result
    assert left_out in skill_names(found["matches"]), found


def _window(characters: int) -> int:
    """A context window whose `LIST_SHARE` holds `characters`, at four a token."""
    return math.ceil(characters / 4 / LIST_SHARE)


@pytest.fixture
def window(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[[int], None]:
    """Sets the run model's context window (its request budget in models.yaml) for later runs."""
    shipped = yaml.safe_load(paths.models_file().read_text())
    path = tmp_path / "models.yaml"
    monkeypatch.setattr(paths, "models_file", lambda: path)

    def tokens(size: int) -> None:
        shipped["llm"]["request_budgets"][shipped["llm"]["model"]] = size
        path.write_text(yaml.safe_dump(shipped))

    return tokens


LONG = "Prepare the Acme renewal pack with pricing, usage and the champion's open questions. " * 3


def _own_skills(home: Path) -> None:
    """50 personal skills whose names and descriptions are long enough to pass the share of a window
    a whole request still fits in."""
    words = "-".join(word.strip(".,'") for word in LONG.split()[:12]).lower()
    for number in range(50):
        _personal(home, f"{number:03}-{words}", LONG)


@dataclass(frozen=True)
class CutWindows:
    roomy: str
    names: list[str]
    shortening: int
    dropping: int
    leaving_out: int


def _cut_windows(rpc: Rpc, fake_openai: FakeOpenAI, window: Callable[[int], None]) -> CutWindows:
    """The list a roomy window gives, and the windows that cut it at each step past the Template
    skills' names alone (`test_over_budget_template_skills_are_cut_before_any_other_skill_is_
    shortened`): `_window(characters)` tokens hold `characters` in their `LIST_SHARE`, at four
    a token, beside `SHORTENED`. The shortening window holds every other description cut to
    half of `LONG`'s, so `LONG` is shortened however long the bundled skills' descriptions
    are."""
    window(ROOMY)
    roomy = _chat(rpc, fake_openai)
    _held_to_share(roomy, ROOMY)
    templates = set(template_skills())
    half = len(" ".join(LONG.split())) // 2
    others = sum(
        len(_cut(line, half)) + 1 for line in _lines(roomy) if _name(line) not in templates
    )
    names = [_name(line) for line in _lines(roomy)]
    names_only = sum(len(name) + 3 for name in names)
    template_names = sum(len(name) + 3 for name in names if name in templates)
    return CutWindows(
        roomy,
        names,
        shortening=_window(template_names + others + _NOTE),
        dropping=_window(names_only + _NOTE + 100),
        leaving_out=_window(names_only - 500),
    )


# The room `SHORTENED` takes under a cut list.
_NOTE = len(SHORTENED) + 1


def _held_to_share(instructions: str, window: int) -> None:
    lines = _section(instructions).splitlines()
    listed = lines[lines.index(YOUR_SKILLS) + 1 :]
    assert sum(len(line) + 1 for line in listed) <= int(window * LIST_SHARE) * 4


def test_over_budget_descriptions_are_shortened_then_dropped_then_own_skills_left_out(
    isolated_home: Path, rpc: Rpc, fake_openai: FakeOpenAI, window: Callable[[int], None]
) -> None:
    _own_skills(isolated_home)
    whole = " ".join(LONG.split())

    cuts = _cut_windows(rpc, fake_openai, window)
    assert all(line.endswith(": " + whole) for line in _lines(cuts.roomy)[:50])

    window(cuts.shortening)
    shortened = _chat(rpc, fake_openai)
    description = _lines(shortened)[0].split(": ", 1)[1]
    assert description.endswith("…") and whole.startswith(description[:-1])
    assert [line[2:].split(": ", 1)[0] for line in _lines(shortened)] == cuts.names
    assert OMITTED not in shortened
    _held_to_share(shortened, cuts.shortening)

    window(cuts.dropping)
    dropped = _chat(rpc, fake_openai)
    assert _lines(dropped) == [f"- {name}" for name in cuts.names]
    assert _section(dropped).splitlines()[-1] == SHORTENED
    assert OMITTED not in dropped
    _held_to_share(dropped, cuts.dropping)

    window(cuts.leaving_out)
    left_out = _chat(rpc, fake_openai)
    assert {f"- {name}" for name in cuts.names[50:]} <= set(_lines(left_out))
    assert len(_lines(left_out)) < len(cuts.names)
    assert OMITTED in _section(left_out)


def test_over_budget_template_skills_are_cut_before_any_other_skill_is_shortened(
    rpc: Rpc, fake_openai: FakeOpenAI, window: Callable[[int], None]
) -> None:
    # The skills Atlas picks most from (Muse's, Grok Bot's built-in, the connected apps' guides,
    # Atlas's own) keep their whole description while a Template skill's can be cut instead.
    templates = set(template_skills())
    window(ROOMY)
    roomy = _lines(_chat(rpc, fake_openai))
    core = [line for line in roomy if _name(line) not in templates]
    cut = [line for line in roomy if _name(line) in templates]
    assert core and cut
    core_room = sum(len(line) + 1 for line in core)
    names_room = sum(len(_name(line)) + 3 for line in cut)

    window(_window(core_room + names_room + 100 * len(cut)))
    shortened = _lines(_chat(rpc, fake_openai))
    assert set(core) <= set(shortened)
    assert any(line.endswith("…") for line in shortened if _name(line) in templates)

    window(_window(core_room + names_room + _NOTE + 100))
    named = _lines(_chat(rpc, fake_openai))
    assert set(core) <= set(named)
    assert {f"- {_name(line)}" for line in cut} <= set(named)

    window(_window(core_room * 9 // 10 + names_room))
    tight = _lines(_chat(rpc, fake_openai))
    assert {f"- {_name(line)}" for line in cut} <= set(tight)
    assert any(line.endswith("…") for line in tight if _name(line) not in templates)


def _name(line: str) -> str:
    return line[2:].split(": ", 1)[0]


def _cut(line: str, longest: int) -> str:
    """`line` with its description shortened to `longest` characters, as the list cuts one."""
    head, _, description = line.partition(": ")
    if len(description) <= longest:
        return line
    return f"{head}: {description_cut.cut(description, longest)}"


def test_a_cut_list_brings_no_skills_changed_note_on_the_next_turn(
    isolated_home: Path, rpc: Rpc, fake_openai: FakeOpenAI, window: Callable[[int], None]
) -> None:
    _own_skills(isolated_home)
    cuts = _cut_windows(rpc, fake_openai, window)

    for size in [cuts.shortening, cuts.dropping, cuts.leaving_out]:
        window(size)
        fake_openai.reply("Ready.")
        fake_openai.reply("Still ready.")
        session = rpc.call("session.create")["session_id"]
        rpc.submit(session, "Prepare a proposal")
        rpc.submit(session, "And the pricing")

        assert "Skills changed since this chat began" not in task_note(fake_openai.requests[-1])


def test_a_subagent_only_skill_is_listed_for_a_subagent_and_not_in_the_chat(
    isolated_home: Path, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    _personal(isolated_home, "page-sweep", "Read every page", front="subagent_only: true\n")
    fake_openai.reply(
        ToolCall(
            "Task",
            {
                "subagent_type": "knowledgeWork",
                "description": "Subagent",
                "prompt": "Sweep acme.com",
            },
        )
    )
    fake_openai.reply("Sweeping acme.com.")
    answered = Hold()
    fake_openai.reply(answered, "Every page read.", when=_subagent)
    fake_openai.reply("Done.")
    fake_openai.reply("Still done.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Sweep acme.com")
    answered.release()
    rpc.events_until_complete(session_id=session)
    rpc.submit(session, "Anything else?")

    chat = [request for request in fake_openai.requests if not _subagent(request)]
    subagent = next(request for request in fake_openai.requests if _subagent(request))
    assert "- page-sweep: Read every page" in _lines(prompt_sent(subagent))
    assert not any("page-sweep" in line for line in _lines(prompt_sent(chat[0])))
    assert "page-sweep" not in task_note(chat[-1])
