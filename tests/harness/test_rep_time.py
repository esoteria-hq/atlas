"""The [Connected: …] line names each connection so the model can tell them apart: a custom
connection, which has no address, by the name the user gave it."""

from atlas.harness.rep_time import connected_label
from atlas.store.connections import Connection


def test_a_lost_custom_connection_is_named_on_the_connected_line() -> None:
    crm = Connection(
        id="conn-crm",
        provider="custom_mcp",
        address="",
        name="Company CRM",
        scopes=(),
        state="needs_reconnect",
        problem=None,
        connected_at=1,
    )

    assert connected_label(crm) == "Company CRM (Custom MCP, needs reconnecting)"


def test_a_custom_connection_with_no_name_is_named_by_its_kind() -> None:
    unnamed = Connection(
        id="conn-unnamed",
        provider="custom_mcp",
        address="",
        name="",
        scopes=(),
        state="connected",
        problem=None,
        connected_at=1,
    )

    assert connected_label(unnamed) == "Custom MCP (Custom MCP)"
