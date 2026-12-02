"""The instructions of Atlas's own proactive runs: a Wake-up's section of the chat's prompt
("## Looking into a change") and a round's ("## Doing rounds"), each built as a real run of its
kind gets it. The other surfaces' sections are tests/harness/test_prompt.py's."""

from tests.harness.test_prompt import kind, own_tools, prompt, v2_section

WAKE = "## Looking into a change"
ROUND = "## Doing rounds"


def test_a_wake_up_works_in_seven_steps_starting_from_what_the_change_undoes() -> None:
    wake = v2_section(prompt("wake_up"), WAKE)

    steps = [
        "1. Understand it.",
        "2. Check what it undoes.",
        "3. Decide what it means for the user",
        "4. If it means something, do all the work you can now",
        "5. Keep Open items true.",
        "6. Show it with PublishResultCard only if it clears the bar: found money",
        "7. If something broke",
    ]
    assert [wake.index(step) for step in steps] == sorted(wake.index(step) for step in steps)
    assert "update or withdraw that work first" in wake
    assert "A quiet finish is a good outcome" in wake


def test_a_wake_up_keeps_its_alarms_asks_and_quiet_bookkeeping() -> None:
    wake = v2_section(prompt("wake_up"), WAKE)

    assert "open_item_id" in wake and "AskUserQuestion" in wake
    assert "an item has one card at a time" in wake
    assert "Creating or updating an Open item" in wake and "ordinary private reply" in wake
    assert "join_card" in wake and "withdraw_card" in wake


def test_a_wake_up_brings_a_new_card_after_an_unanswered_one_only_for_news() -> None:
    wake = v2_section(prompt("wake_up"), WAKE)

    assert "last card went unanswered" in wake and "Decisions asked" in wake
    assert "needs news since then" in wake and "never the same ask again" in wake
    assert "silence is neither a yes nor a no" in wake


def test_a_wake_up_adds_a_machines_reports_to_one_item_that_its_end_closes() -> None:
    wake = v2_section(prompt("wake_up"), WAKE)

    assert "adds to the item for the thing it reports on" in wake
    assert "never a new item per report" in wake
    assert "(merged, closed, resolved) closes that item" in wake
    assert "A routine report on something the user asked you to watch" in wake
    assert "no card unless they asked to hear it" in wake


def test_a_wake_up_raises_a_failure_only_when_it_blocks_real_work() -> None:
    wake = v2_section(prompt("wake_up"), WAKE)

    assert "always speak" not in wake
    assert "blocks real work, say so on a card with the fix" in wake
    assert "door" not in wake and "figure" not in wake


def test_a_wake_up_says_silence_never_closes_an_item_once() -> None:
    text = prompt("wake_up")

    assert text.count("alone never closes it") == 1
    assert "Age or silence alone" not in text


def test_atlas_own_work_hears_that_only_work_needing_the_user_alerts_them() -> None:
    text = prompt("atlas_own")

    assert "Notify when there is useful work" not in text
    assert "alerts the user only when it needs them" in text


def test_a_wake_up_keeps_open_items_for_anything_going_on() -> None:
    wake = v2_section(prompt("wake_up"), WAKE)

    assert "unfinished outcome" not in wake
    assert "anything else the user has going on that will one day be over" in wake


def test_a_wake_up_and_a_check_put_an_items_live_cards_first() -> None:
    wake = v2_section(prompt("wake_up"), WAKE)
    check = prompt("open_item_check")

    for surface in (wake, check):
        assert "An item's live cards come first." in surface
        assert "join_card" in surface and "withdraw_card" in surface
    # A saved routine's run and a brief's have the tools but no Open item of their own.
    assert {"UpdateOpenItems", "PublishResultCard"} <= own_tools(kind("routine", "routineRun"))
    for other in ("routine_run", "brief"):
        assert "An item's live cards come first." not in prompt(other)


def test_a_round_triages_into_open_items_and_leaves_the_card_to_a_wake_up() -> None:
    text = v2_section(prompt("round"), ROUND)

    assert "the first message is your own account" in text
    assert "Open items, all of them" in text
    assert "start a Wake-up for it with StartWakeUp" in text and "brings any card" in text
    assert "naming the item, why it needs work now and what you read for it" in text
    assert "Next check as now" not in text and "a reminder for a later time" in text
    assert "the Wake-ups you started" in text
    assert "brings no card" in text and "WriteRoundNote" in text
    assert "PublishResultCard" not in text and "AskUserQuestion" not in text
    assert "withdraw_card" in text


def test_a_round_builds_on_other_work_and_leaves_down_what_the_user_put_down() -> None:
    text = v2_section(prompt("round"), ROUND)

    assert text.index("what other work already did") < text.index("Open items, all of them")
    assert "rather than doing it again" in text
    assert "since each was last looked at" in text
    assert "Leave work already in progress" in text
    assert "set aside or dismissed stays down unless something about it has changed" in text
    assert "sign-in expired" in text and "only when it blocks real work" in text
    assert "naming the apps you went over" in text


def test_a_round_starts_a_new_card_for_an_item_whose_last_went_unanswered_only_for_news() -> None:
    text = v2_section(prompt("round"), ROUND)

    assert "last card went unanswered" in text
    assert "only for news since then" in text and "never the same ask again" in text
    assert "silence is neither a yes nor a no" in text and "the item stays open" in text
