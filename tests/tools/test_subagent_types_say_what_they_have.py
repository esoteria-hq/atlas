"""What the main agent is told of each Subagent type says only what that type has on this
profile, and sends sheets, documents and decks to knowledgeWork."""

from datetime import UTC, datetime

import pytest

from atlas.harness import subagent_prompt
from atlas.skills import catalog
from atlas.tools import subagent_types
from atlas.tools.subagent_types import offered_in


def _offered(
    monkeypatch: pytest.MonkeyPatch, *, cloud_computer: bool, atlas_chrome: bool = False
) -> dict[str, str]:
    monkeypatch.setattr(subagent_types, "has_cloud_computer", lambda: cloud_computer)
    monkeypatch.setattr(subagent_types, "has_browser", lambda: cloud_computer or atlas_chrome)
    return {name: text for name, text in offered_in("chat").items()}


def test_without_a_cloud_computer_no_type_promises_its_shell(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    offered = _offered(monkeypatch, cloud_computer=False)

    assert "cloud computer" not in offered["executor"]
    assert "cloud computer" not in offered["knowledgeWork"]
    assert "computerUse" not in offered


def test_the_executor_says_what_it_lacks_and_sends_documents_to_knowledgework(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    executor = _offered(monkeypatch, cloud_computer=False)["executor"]

    assert "It has no browser, desktop, skill, document or Subagent tools" in executor
    assert "decks, spreadsheets and documents go to knowledgeWork" in executor
    assert "computerUse" not in executor


def test_with_a_cloud_computer_the_executor_has_its_shell_and_browsing_goes_to_computeruse(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    offered = _offered(monkeypatch, cloud_computer=True)

    assert "the cloud computer's shell and files" in offered["executor"]
    assert "browser and desktop work to computerUse" in offered["executor"]
    assert "the cloud computer's shell and files" in offered["knowledgeWork"]
    assert "the document tools and skills of its own" in offered["knowledgeWork"]


def test_with_atlas_chrome_alone_browsing_goes_to_computeruse_and_no_type_has_a_shell(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    offered = _offered(monkeypatch, cloud_computer=False, atlas_chrome=True)

    assert "computerUse" in offered
    assert "and browser work to computerUse" in offered["executor"]
    assert "desktop work to computerUse" not in offered["executor"]
    assert "cloud computer's shell" not in offered["executor"]
    assert "cloud computer's shell" not in offered["knowledgeWork"]


def test_knowledgework_is_started_once_its_deliverables_skill_settled_what_needs_the_user(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    knowledge = _offered(monkeypatch, cloud_computer=False)["knowledgeWork"]

    assert "load that deliverable's skill (slides for a deck, xlsx, docx or pdf)" in knowledge
    assert "the Subagent cannot ask them" in knowledge


@pytest.mark.parametrize("name", ["slides", "docx", "xlsx", "pdf"])
def test_each_office_skill_says_to_read_it_before_a_knowledgework_task(name: str) -> None:
    (skill,) = [s for s in catalog.catalog() if s.origin == "bundled" and s.name == name]

    assert skill.description.startswith("Before ")
    assert "Read it before you start a knowledgeWork Task" in skill.description


def test_computeruse_is_said_to_attempt_every_captcha_before_handing_the_screen_over(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    computer = _offered(monkeypatch, cloud_computer=True)["computerUse"]

    assert "A captcha is not a human step: it attempts every one itself" in computer
    assert "only after it tried and could not get past it" in computer
    assert "ClickElement mode hold and hold_ms" in computer


def test_without_a_cloud_computer_usercomputeruse_never_points_to_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    no_browser = _offered(monkeypatch, cloud_computer=False, atlas_chrome=False)["userComputerUse"]
    with_chrome = _offered(monkeypatch, cloud_computer=False, atlas_chrome=True)["userComputerUse"]

    for text in (no_browser, with_chrome):
        assert "cloud computer" not in text
        assert "Screenshot" not in text
    assert "computerUse" not in no_browser
    assert "websites go to computerUse" in with_chrome

    prompt = subagent_prompt.build(
        "userComputerUse",
        tool_names={"ListComputerApps", "FocusComputerApp"},
        assignment="Your assignment: check Notes.",
        started_at=datetime(2026, 12, 9, 12, 0, tzinfo=UTC),
        zone=None,
        user_name="Dana",
        cloud_computer=False,
    )
    assert "cloud computer" not in prompt
    assert "FocusComputerApp" in prompt
    assert "fall back to computerUse" in with_chrome
    assert "FocusComputerApp" in with_chrome
