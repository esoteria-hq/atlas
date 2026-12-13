"""A save that would overfill USER.md or MEMORY.md moves lines to Archived memory instead."""

from collections.abc import Callable
from datetime import datetime
from zoneinfo import ZoneInfo

from atlas import paths
from atlas.memory import learnings, log
from atlas.memory.daily import Said
from atlas.memory.layout import CHAR_LIMIT, RULES, Line, Section, used
from atlas.memory.store import MemoryStore, prompt_blocks


def _filling(section: Section, line: Callable[[int], str]) -> list[str]:
    """`line(0)`, `line(1)` and on, as many as MEMORY.md holds under its cap in `section`: the
    next would overfill it."""
    lines: list[str] = []
    while (
        used("memory", [Line(section, text) for text in [*lines, line(len(lines))]]) <= CHAR_LIMIT
    ):
        lines.append(line(len(lines)))
    return lines


OSLO = ZoneInfo("Europe/Oslo")
FACTS = _filling(
    "facts", lambda n: f"Account {n:03} renews in March of next year, worth about $40k."
)
NEW_FACT = "Northwind signed a two-year deal worth $120k in October."
BOARD = "Never email the board."
BOARD_RULES = _filling(
    "preferences", lambda n: f"Never email account {n:03}'s board; I write to them myself, always."
)


def _said(on: str, *, inferred: bool = False) -> MemoryStore:
    at = datetime.fromisoformat(f"{on}T10:00").replace(tzinfo=OSLO)
    said = Said("chat", "Account notes", "7", "s_1", at, inferred=inferred)
    return MemoryStore(said=lambda: said)


def _add_all(store: MemoryStore, facts: list[str]) -> None:
    assert store.apply_batch("memory", [{"action": "add", "content": f} for f in facts])["success"]


def _facts() -> list[str]:
    return [line.text for line in MemoryStore().lines("memory") or []]


def _archived(query: str) -> list[str]:
    return [
        found["fact"]
        for found in learnings.search(query, 500, forgotten=lambda _: False)
        if found.get("archived")
    ]


def test_a_full_memory_takes_a_new_fact_and_moves_its_oldest_inferred_line_to_archived_memory() -> (
    None
):
    _add_all(_said("2026-09-01", inferred=True), FACTS[:1])
    _add_all(_said("2026-09-02", inferred=True), FACTS[1:2])
    _add_all(_said("2026-10-01"), FACTS[2:])

    saved = _said("2026-10-30").add("memory", NEW_FACT)

    assert saved["success"] is True
    assert saved["archived"] == [FACTS[0]]
    assert _facts() == [*FACTS[1:], NEW_FACT]
    assert _archived("Account 000") == [FACTS[0]]
    assert all(FACTS[0] not in block for block in prompt_blocks())
    moves = [(c.target, c.op, c.text) for c in log.read() or [] if c.op == "archive"]
    assert moves == [("memory", "archive", FACTS[0])]
    assert paths.archived_memory_file().parent == paths.memory_file().parent


def test_the_users_own_words_stay_in_view_while_an_inferred_line_is_left_to_move() -> None:
    _add_all(_said("2026-09-01"), FACTS[:-2])
    _add_all(_said("2026-10-20", inferred=True), FACTS[-2:])

    first = _said("2026-10-30").add("memory", NEW_FACT)
    second = _said("2026-10-30").add("memory", "Globex renewed for three years at $90k a year.")
    third = MemoryStore().add("memory", "Initech moved its renewal to June, worth about $25k.")

    assert [first["archived"], second["archived"]] == [[FACTS[-2]], [FACTS[-1]]]
    assert third["archived"] == [FACTS[0]]
    assert _facts()[-3:] == [
        NEW_FACT,
        "Globex renewed for three years at $90k a year.",
        "Initech moved its renewal to June, worth about $25k.",
    ]
    assert sorted(_archived("Account")) == [FACTS[0], FACTS[-2], FACTS[-1]]


def test_a_line_too_long_to_fit_however_much_room_is_made_is_refused() -> None:
    _add_all(_said("2026-10-01"), FACTS[:3])
    before = _facts()

    refused = MemoryStore().add("memory", "x" * (CHAR_LIMIT + 1))

    assert refused["success"] is False
    assert "even with every line that can leave moved to Archived memory" in refused["error"]
    assert _facts() == before
    assert _archived("Account") == []


def test_a_preference_stays_in_view_however_old_while_a_fact_moves_out() -> None:
    assert _said("2026-09-01", inferred=True).add("memory", BOARD, "Preferences")["success"]
    _add_all(_said("2026-10-01"), FACTS)

    saved = _said("2026-10-30").add("memory", NEW_FACT)

    assert saved["archived"] == [FACTS[0]]
    assert BOARD in MemoryStore().entries("memory")
    assert any(BOARD in block for block in prompt_blocks())
    assert _archived("board") == []


def test_a_save_that_fits_only_by_moving_a_preference_out_is_refused_as_full() -> None:
    pref_cap = RULES["preferences"].max_chars or CHAR_LIMIT
    rules: list[str] = []
    while True:
        candidate = f"Never email account {len(rules):03}'s board; I write to them myself, always."
        if used("memory", [Line("preferences", text) for text in [*rules, candidate]]) > pref_cap:
            break
        rules.append(candidate)
    assert _said("2026-09-01").apply_batch(
        "memory", [{"action": "add", "content": r, "section": "Preferences"} for r in rules]
    )["success"]

    rule = "Never email the board; anything for them goes through me first."
    refused = _said("2026-10-30").add("memory", rule, "Preferences")
    fact = _said("2026-10-30").add("memory", NEW_FACT)

    assert refused["success"] is False
    assert "Preferences" in refused["error"]
    assert fact["success"] is True
    assert "archived" not in fact
    assert NEW_FACT in MemoryStore().entries("memory")
    assert _archived("Northwind") == []
    assert _archived("board") == []
