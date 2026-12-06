"""UpdateOpenItems offers the model only its file actions, each of which goes through the block's
checks: read, write (the item's whole block), close, search_closed and withdraw_card."""

from atlas.tools.registry import assemble_tools


def test_the_model_is_offered_only_the_file_actions() -> None:
    _, catalog = assemble_tools("chat")
    [tool] = [each for each in catalog if each["name"] == "UpdateOpenItems"]

    assert tool["parameters"]["properties"]["action"]["enum"] == [
        "read",
        "write",
        "close",
        "search_closed",
        "withdraw_card",
    ]
