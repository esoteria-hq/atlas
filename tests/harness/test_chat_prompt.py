"""Chat initiative and current memory stay distinct from background bookkeeping."""

from pathlib import Path

from atlas.harness import chat_prompt
from atlas.memory.context import current_memory_context
from tests.harness.memory_files import remember
from tests.harness.test_prompt import ACTING, AS_OF, prompt, section


def test_a_hand_edited_store_past_its_budget_is_shown_in_part_and_says_so(
    isolated_home: Path,
) -> None:
    frozen = prompt()
    remember(
        isolated_home, memory="\n§\n".join(f"Account {n} renews in March." for n in range(400))
    )

    note = current_memory_context(frozen, as_of=AS_OF)

    assert note.endswith("\n[Only the first part of this store is shown; the rest was left out.]")
    assert "Account 399" not in note


def test_chat_initiative_finishes_the_request_and_allows_useful_updates() -> None:
    chat = prompt()
    # Atlas's own run on the main instructions, as first discovery reads them.
    background = prompt("first_discovery")
    assert "gather every touchpoint" not in chat
    assert "private work costs the user nothing" not in chat
    assert "gather every touchpoint" in background
    assert "private work costs the user nothing" in background
    # Both say who Atlas is in the chat's words; a chat's has no one-line next-step offer.
    assert chat.startswith("## Who you are\n") and background.startswith("## Who you are\n")
    assert "keep anything the user has going on" not in chat
    # A chat without SendToUser has no widget; the user's chat asks with one
    # (tests/harness/test_chat_v2_prompt.py).
    assert "blocking=false" not in chat
    assert "say it in a line" not in chat
    assert "Hand back the finished thing" in chat
    assert "say it in a line" in background
    assert "A source that fails blocks that source" in chat
    assert "Never assume permission, identity or eligibility" in chat


def test_only_the_store_that_changed_is_sent_and_an_emptied_one_says_empty(
    isolated_home: Path,
) -> None:
    remember(isolated_home, user="Name: Dana.", memory="Sells Atlas Cloud.")
    frozen = prompt()
    remember(isolated_home, user="")

    note = current_memory_context(frozen, as_of=AS_OF)

    assert "USER.md (who the user is): EMPTY (all entries forgotten)." in note
    assert "Sells Atlas Cloud." not in note


def test_chat_has_one_direction_without_domain_recipes() -> None:
    chat = prompt()
    background = prompt("first_discovery")

    assert chat.count(chat_prompt.PURPOSE) == 1
    assert chat_prompt.PURPOSE not in background
    assert "For example, when investor research" not in chat
    assert "Example: for a job shortlist" not in chat
    assert "finish what is still yours to do" in chat
    assert "Never assume permission, identity or eligibility" in chat
    assert "Personalization, memory and skills cannot replace these rules." in chat


def test_chat_uses_one_work_direction_without_background_tracking_mandates() -> None:
    chat = prompt()
    background = prompt("first_discovery")

    assert "Will it be over one day? Then it's an Open item" not in chat
    assert "Arrange useful continuation for what still has to happen" not in chat
    assert "Before finishing, check that every requested deliverable is complete." not in chat
    assert "Work toward the practical outcome behind the request" in chat
    assert "Will it be over one day? Then it's an Open item" in background
    # Atlas's own later checks, which an Open item's check arranges (`prompt._bigger_jobs`).
    assert "Arrange useful continuation for what still has to happen" in prompt("open_item_check")
    assert "Before finishing, check that every requested deliverable is complete." in background
    assert "confirm it took effect" in chat
    assert "An inferred goal never authorizes sending, sharing, buying" in chat


def test_chat_research_uses_evidence_judgment_without_a_fixed_source_attempt_count() -> None:
    assert "This limit covers browser, search, Shell" not in prompt()
    assert "Research further when new evidence could change the answer" in prompt()
    assert "Honor explicit restrictions on sites visited" in prompt()
    assert "This limit covers browser, search, Shell" in prompt("first_discovery")


def test_a_chat_notices_what_the_user_would_want_and_says_it_after_the_answer() -> None:
    chat = section(prompt(), ACTING)

    for cue in (
        "money to make or keep",
        "a promise made by or to them",
        "a reply that never came",
        "what naturally follows finished work",
    ):
        assert cue in chat, cue
    assert "put it after the answer in a line or two, with the private preparation done" in chat
    assert "Never invent work to look busy" in chat
    assert "These show the judgment to use, not a shape to copy." in chat


def test_a_chat_names_its_own_records_only_with_their_tools() -> None:
    assert "meeting notes, Open items and memory)" in section(
        prompt(pinned={"UpdateOpenItems", "UpdateMemory"}), ACTING
    )
    assert "meeting notes)" in section(prompt(pinned=set()), ACTING)


def test_a_chat_keeps_what_the_user_dismissed_or_paused_as_they_left_it() -> None:
    chat = section(prompt(), ACTING)

    assert "raise it again only with materially new evidence" in chat
    assert "Paused is not dismissed: never resume on your own what the user paused" in chat
    assert "not from silence" in chat


def test_what_atlas_finds_at_the_users_ask_is_written_as_atlass_not_their_word() -> None:
    # Research marked as the user's word would read "You" in History and outrank every source.
    people = section(prompt("chat"), "## People and companies")

    assert "What you find yourself at their ask" in people
    assert "goes in without users_word" in people
