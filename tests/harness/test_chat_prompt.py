"""Chat initiative and current memory stay distinct from background bookkeeping."""

from pathlib import Path

from atlas.memory.context import current_memory_context
from tests.harness.memory_files import remember
from tests.harness.test_prompt import AS_OF, prompt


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


def test_only_the_store_that_changed_is_sent_and_an_emptied_one_says_empty(
    isolated_home: Path,
) -> None:
    remember(isolated_home, user="Name: Dana.", memory="Sells Atlas Cloud.")
    frozen = prompt()
    remember(isolated_home, user="")

    note = current_memory_context(frozen, as_of=AS_OF)

    assert "USER.md (who the user is): EMPTY (all entries forgotten)." in note
    assert "Sells Atlas Cloud." not in note
