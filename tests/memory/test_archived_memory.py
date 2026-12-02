"""Making room, through the memory writer's public interface (`atlas.memory.store`): a save that
would push USER.md or MEMORY.md past its 4,000 characters moves lines to Archived memory instead
of being refused, lines Atlas inferred before the user's own words, oldest evidence first, never
a Preference; an archived line is never in the prompt, every move is in the memory log, and search
still finds it (.scratch/atlas-memory/spec.md, rule 6)."""

from datetime import datetime
from zoneinfo import ZoneInfo

from atlas import paths
from atlas.memory import learnings, log
from atlas.memory.daily import Said
from atlas.memory.store import MemoryStore, prompt_blocks

OSLO = ZoneInfo("Europe/Oslo")
# 64 lines of these fill 3,968 of MEMORY.md's 4,000 characters.
FACTS = [f"Account {n:03} renews in March of next year, worth about $40k." for n in range(64)]
NEW_FACT = "Northwind signed a two-year deal worth $120k in October."
BOARD = "Never email the board."
# 59 lines of these fill 3,953 of MEMORY.md's 4,000 characters.
BOARD_RULES = [
    f"Never email account {n:03}'s board; I write to them myself, always." for n in range(59)
]


def _said(on: str, *, inferred: bool = False) -> MemoryStore:
    """A store whose saves were learned in chat on `on` (YYYY-MM-DD), inferred or said outright."""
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
    _add_all(_said("2026-09-01"), FACTS[:62])
    _add_all(_said("2026-10-20", inferred=True), FACTS[62:])

    first = _said("2026-10-30").add("memory", NEW_FACT)
    second = _said("2026-10-30").add("memory", "Globex renewed for three years at $90k a year.")
    third = MemoryStore().add("memory", "Initech moved its renewal to June, worth about $25k.")

    assert [first["archived"], second["archived"]] == [[FACTS[62]], [FACTS[63]]]
    # With nothing inferred left, the user's oldest words leave, never the line just saved.
    assert third["archived"] == [FACTS[0]]
    assert _facts()[-3:] == [
        NEW_FACT,
        "Globex renewed for three years at $90k a year.",
        "Initech moved its renewal to June, worth about $25k.",
    ]
    assert sorted(_archived("Account")) == [FACTS[0], FACTS[62], FACTS[63]]


def test_a_line_too_long_to_fit_however_much_room_is_made_is_refused() -> None:
    _add_all(_said("2026-10-01"), FACTS[:3])
    before = _facts()

    refused = MemoryStore().add("memory", "x" * 4_001)

    assert refused["success"] is False
    assert "even with every line that can leave moved to Archived memory" in refused["error"]
    assert _facts() == before
    assert _archived("Account") == []


def test_a_preference_stays_in_view_however_old_while_a_fact_moves_out() -> None:
    """Atlas follows a rule only while it is in the prompt, so the oldest line, inferred, stays
    when it is a Preference."""
    assert _said("2026-09-01", inferred=True).add("memory", BOARD, "Preferences")["success"]
    _add_all(_said("2026-10-01"), FACTS)

    saved = _said("2026-10-30").add("memory", NEW_FACT)

    assert saved["archived"] == [FACTS[0]]
    assert BOARD in MemoryStore().entries("memory")
    assert any(BOARD in block for block in prompt_blocks())
    assert _archived("board") == []


def test_a_save_that_fits_only_by_moving_a_preference_out_is_refused_as_full() -> None:
    """A file of rules alone has nothing that may leave but a new fact itself, which goes straight
    to Archived memory; a new rule can't, so it is refused and nothing moves."""
    assert _said("2026-09-01").apply_batch(
        "memory", [{"action": "add", "content": r, "section": "Preferences"} for r in BOARD_RULES]
    )["success"]

    rule = "Never email the board; anything for them goes through me first."
    refused = _said("2026-10-30").add("memory", rule, "Preferences")
    fact = _said("2026-10-30").add("memory", NEW_FACT)

    assert refused["success"] is False
    assert "even with every line that can leave moved to Archived memory" in refused["error"]
    assert fact["archived"] == [NEW_FACT]
    assert MemoryStore().entries("memory") == BOARD_RULES
    assert _archived("board") == []
