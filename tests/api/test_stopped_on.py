"""What a failed card held by its lost connection says it waits for (`atlas.api.stopped_on`): the
app as the user knows it, a custom connection by the name they gave it."""

from atlas.api.stopped_on import sentence
from atlas.store.connections import Connection


def test_a_card_a_lost_custom_connection_holds_waits_for_it_by_the_users_name() -> None:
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

    assert sentence("tool.action", "failed", crm, "Update the Acme account") == (
        "Atlas can't update the Acme account until Company CRM is back."
    )
    assert sentence("tool.action", "failed", crm, None) == (
        "Atlas can't send this until Company CRM is back."
    )
