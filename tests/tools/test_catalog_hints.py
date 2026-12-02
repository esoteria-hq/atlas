"""The catalog's hints name only tools Atlas has, each in one line, and never one the chat sends:
a sent tool's description is already in front of the model."""

from atlas.tools.discovery import CHAT_ALWAYS_SENT
from atlas.tools.registry import CATALOG_HINTS, registered_names


def test_every_hint_is_one_line_for_a_tool_atlas_has_and_the_chat_finds() -> None:
    for tool, hint in CATALOG_HINTS.items():
        assert tool in registered_names(), tool
        assert tool not in CHAT_ALWAYS_SENT, tool
        assert hint and "\n" not in hint and hint.endswith((".", ")")), tool


def test_update_memory_never_claims_both_files_are_in_view() -> None:
    from atlas.tools.registry import description_of

    # A routine run, a check or a brief has UpdateMemory but no memory in its prompt.
    assert "in front of you every turn" not in (description_of("UpdateMemory") or "")


def test_update_memory_says_how_forget_finds_its_line() -> None:
    from atlas.tools.registry import description_of

    # A forget names its line by its text, or a part of it that names no other line
    # (`matching.find_unique_match`), so the tool says that rather than "the exact text".
    described = description_of("UpdateMemory") or ""
    assert "exact recorded text" not in described
    assert "or a part of it no other line holds" in described
