"""A run kind's tools: what a session of each kind pins, and the properties its tools must agree
with (`registry.kind_tools`, `run_kind.RunKind`)."""

import pytest

from atlas.store.run_kind import KINDS, RunKind
from atlas.tools.registry import SEND_TO_USER, capability_names, kind_tools
from atlas.tools.toolsets import SUBAGENT_TOOLS

ROOTS = [kind for kind in KINDS if not kind.subagent]


@pytest.mark.parametrize("kind", ROOTS, ids=lambda kind: kind.name)
def test_a_kind_talks_through_send_to_user_exactly_when_it_is_offered(kind: RunKind) -> None:
    offered = capability_names(*kind_tools(kind))

    assert (SEND_TO_USER in offered) == kind.talks_through_send_to_user


@pytest.mark.parametrize("kind", [k for k in KINDS if k.never_asks], ids=lambda kind: kind.name)
def test_a_kind_that_never_asks_starts_no_subagent(kind: RunKind) -> None:
    assert not capability_names(*kind_tools(kind)) & SUBAGENT_TOOLS


def test_a_rebuilt_root_keeps_its_to_do_list_and_a_subagent_its_narrowing() -> None:
    routine = next(kind for kind in KINDS if kind.name == "routine_run")
    executor = next(kind for kind in KINDS if kind.name == "executor")

    rebuilt_root = capability_names(*kind_tools(routine, pinned=frozenset({"Read"})))
    rebuilt_helper = capability_names(*kind_tools(executor, pinned=frozenset({"Read"})))

    assert {"Read", "TodoWrite"} <= rebuilt_root
    assert "TodoWrite" not in rebuilt_helper


@pytest.mark.parametrize("name", ["chat", "discussion", "brief_discussion"])
def test_a_chat_stored_before_set_writing_first_gains_it_when_rebuilt(name: str) -> None:
    # The user can say "you check in too much" in a chat they had before the tool existed.
    kind = next(kind for kind in KINDS if kind.name == name)

    assert "SetWritingFirst" in capability_names(*kind_tools(kind, pinned=frozenset({"Read"})))


def test_a_rebuilt_routine_run_does_not_gain_set_writing_first() -> None:
    # Only the user's own words change it, and a routine's run has none.
    routine = next(kind for kind in KINDS if kind.name == "routine_run")

    assert "SetWritingFirst" not in capability_names(
        *kind_tools(routine, pinned=frozenset({"Read"}))
    )
