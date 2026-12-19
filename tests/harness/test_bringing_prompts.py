"""Tests that bringing levels control background prompts and standalone FYI cards are distinct
from tracked Open items (Phase 3 Item #13)."""

from atlas.harness import background_run_text, coordinator_prompt, lessons_note, run_surface_text


def test_wake_up_and_open_item_prompts_defer_to_bringing_level() -> None:
    wake = background_run_text.wake_up(["PublishResultCard", "ReadTranscript"])
    check = background_run_text.open_item_check(["PublishResultCard", "ReadTranscript"])

    assert "Stay quiet by default" not in wake
    assert "Stay quiet by default" not in check
    assert "bringing level" in wake
    assert "bringing level" in check


def test_wake_surface_separates_standalone_fyi_cards_from_open_items() -> None:
    text = run_surface_text.WAKE_SURFACE
    assert "bringing level" in text
    assert "standalone" in text.lower()
    assert "artificial Open item" in text
    assert "A quiet finish is a good outcome" not in text
    assert "engineering" in text.lower()


def test_round_work_and_coordinator_prompts_honor_bringing_and_broad_domains() -> None:
    assert "standalone" in run_surface_text.ROUND_WORK.lower()
    assert "Eager" in run_surface_text.ROUND_WORK
    assert "bringing level" in coordinator_prompt.STANDING_JOB
    assert "bringing level" in coordinator_prompt.ROUND_STANDING_JOB
    assert "engineering" in coordinator_prompt.STANDING_JOB.lower()
    assert "standalone" in coordinator_prompt.STANDING_JOB.lower()


def test_eager_bar_authorizes_standalone_fyi_and_overrides_quiet_habit() -> None:
    eager = lessons_note.BAR["eager"]
    assert "standalone" in eager.lower()
    assert "overriding any default habit to stay quiet" in eager
    assert "engineering" in eager.lower()
    assert "outage" in lessons_note.BAR["quiet"].lower()
