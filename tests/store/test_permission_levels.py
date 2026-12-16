"""Each connected account's actions' permission levels as the store keeps them."""

import sqlite3

import pytest

from atlas.store import custom_mcp
from atlas.store import permission_levels as levels
from atlas.store.connections import delete_connection, list_connections


def _gmail(database: sqlite3.Connection) -> str:
    return next(c.id for c in list_connections(database) if c.provider == "google")


def test_every_action_starts_on_auto_review_with_its_drafts_on(
    database: sqlite3.Connection,
) -> None:
    kept = levels.permission(database, _gmail(database), "email_send")

    assert kept == levels.ActionPermission(enabled=True, level="auto_review", drafts_off=False)
    assert kept.effective == "auto_review"
    assert levels.drafts_off(database, _gmail(database), "email_send") is False


def test_a_level_and_drafts_off_are_kept_for_that_account_and_action_alone(
    database: sqlite3.Connection,
) -> None:
    gmail = _gmail(database)
    levels.set_permission(database, gmail, "email_send", level="always_allow", now=1.0)
    levels.set_permission(database, gmail, "email_send", drafts_off=True, now=2.0)

    assert levels.permission(database, gmail, "email_send") == levels.ActionPermission(
        enabled=True, level="always_allow", drafts_off=True
    )
    assert levels.drafts_off(database, gmail, "email_send") is True
    assert levels.permission(database, gmail, "EditCalendarEvent").level == "auto_review"
    assert levels.permissions(database, gmail) == {
        "SendEmail": levels.ActionPermission(True, "always_allow", True)
    }


def test_a_level_kept_under_a_tools_old_name_is_the_level_of_the_tool_now(
    database: sqlite3.Connection,
) -> None:
    gmail = _gmail(database)
    database.execute(
        "INSERT INTO permission_levels (connection_id, action, enabled, level, drafts_off,"
        " changed_at) VALUES (?, 'google_api_call', 0, 'needs_approval', 0, 1.0)",
        (gmail,),
    )

    assert levels.permission(database, gmail, "RunGoogleMethod").effective == "off"

    levels.set_permission(database, gmail, "RunGoogleMethod", enabled=True, now=2.0)

    assert levels.permission(database, gmail, "RunGoogleMethod").effective == "needs_approval"
    assert set(levels.permissions(database, gmail)) == {"RunGoogleMethod"}


def test_a_research_tools_level_kept_under_its_old_name_holds_with_no_migration(
    database: sqlite3.Connection,
) -> None:
    database.execute(
        "INSERT INTO connections (id, provider, address, account_key, name, connected_at)"
        " VALUES ('c_apollo', 'apollo', 'maya', 'apollo:maya', 'Maya', 1)"
    )
    database.execute(
        "INSERT INTO permission_levels (connection_id, action, enabled, level, drafts_off,"
        " changed_at) VALUES ('c_apollo', 'prospects_find', 1, 'needs_approval', 0, 1.0)"
    )

    assert levels.permission(database, "c_apollo", "FindApolloProspects").level == (
        "needs_approval"
    )
    assert set(levels.permissions(database, "c_apollo")) == {"FindApolloProspects"}


def test_an_apps_action_named_like_an_old_atlas_tool_keeps_its_own_id_and_level(
    database: sqlite3.Connection,
) -> None:
    database.execute(
        "INSERT INTO connections (id, provider, address, account_key, name, connected_at)"
        " VALUES ('c_github', 'github', 'maya', 'github:maya', 'Maya', 1)"
    )
    # GitHub's own delete_file, which Atlas's old file delete (now DeleteFile) was also called.
    levels.set_permission(database, "c_github", "delete_file", enabled=False, now=1.0)
    levels.set_permission(database, "c_github", "create_or_update_file", drafts_off=True, now=2.0)
    levels.set_permission(database, "c_github", "delete_file", drafts_off=True, now=3.0)

    assert set(levels.permissions(database, "c_github")) == {"delete_file", "create_or_update_file"}
    assert levels.permission(database, "c_github", "delete_file").effective == "off"
    assert levels.permission(database, "c_github", "DeleteFile") == levels.ActionPermission()
    assert ("c_github", "delete_file") in levels.drafts_off_everywhere(database)


def test_off_is_the_toggle_and_switching_back_on_keeps_the_level(
    database: sqlite3.Connection,
) -> None:
    gmail = _gmail(database)
    levels.set_permission(database, gmail, "EditCrmRecord", level="needs_approval", now=1.0)
    levels.set_permission(database, gmail, "EditCrmRecord", enabled=False, now=2.0)

    assert levels.permission(database, gmail, "EditCrmRecord").effective == "off"

    levels.set_permission(database, gmail, "EditCrmRecord", enabled=True, now=3.0)

    assert levels.permission(database, gmail, "EditCrmRecord").effective == "needs_approval"


def test_a_connection_disconnected_takes_its_levels_with_it(
    database: sqlite3.Connection,
) -> None:
    gmail = _gmail(database)
    levels.set_permission(database, gmail, "email_send", enabled=False, now=1.0)

    delete_connection(database, gmail)

    assert database.execute("SELECT COUNT(*) FROM permission_levels").fetchone() == (0,)


def _tool(name: str, *, enabled: bool) -> dict[str, object]:
    tool: dict[str, object] = {
        "name": name,
        "description": f"{name} things",
        "input_schema": {"type": "object"},
    }
    return {**tool, "digest": custom_mcp.digest(tool), "enabled": enabled}


def test_a_custom_mcp_tools_toggle_is_its_selection_and_its_level_is_kept_here(
    database: sqlite3.Connection,
) -> None:
    saved = custom_mcp.save(
        database,
        name="Tracker",
        url="https://mcp.example.com/mcp",
        auth="anonymous",
        tools=[_tool("create_ticket", enabled=True), _tool("delete_ticket", enabled=False)],
        now=1.0,
    )

    assert levels.permission(database, saved.id, "create_ticket").enabled is True
    assert levels.permission(database, saved.id, "delete_ticket").effective == "off"

    levels.set_permission(database, saved.id, "create_ticket", enabled=False, now=2.0)
    levels.set_permission(database, saved.id, "delete_ticket", enabled=True, now=2.0)
    levels.set_permission(database, saved.id, "delete_ticket", level="needs_approval", now=3.0)

    selected = {t["name"]: t["enabled"] for t in custom_mcp.get(database, saved.id).tools}
    assert selected == {"create_ticket": False, "delete_ticket": True}
    assert levels.permission(database, saved.id, "create_ticket").effective == "off"
    assert levels.permission(database, saved.id, "delete_ticket").effective == "needs_approval"


def test_a_tool_the_server_never_listed_cannot_be_switched_on(
    database: sqlite3.Connection,
) -> None:
    saved = custom_mcp.save(
        database,
        name="Tracker",
        url="https://mcp.example.com/mcp",
        auth="anonymous",
        tools=[_tool("create_ticket", enabled=True)],
        now=1.0,
    )

    with pytest.raises(ValueError, match="Refresh tools"):
        levels.set_permission(database, saved.id, "wipe_everything", enabled=True, now=2.0)


def test_sibling_connection_ids_matches_connected_same_provider_accounts_only(
    database: sqlite3.Connection,
) -> None:
    from atlas.store.connections import mark_needs_reconnect, save_connection

    first = _gmail(database)
    second = save_connection(
        database, provider="google", address="work@example.com", name="Work", scopes=(), now=2.0
    )
    lost = save_connection(
        database, provider="google", address="old@example.com", name="Old", scopes=(), now=3.0
    )
    mark_needs_reconnect(database, lost, "Expired", reason="expired", now=4.0)
    save_connection(
        database, provider="slack", address="work@example.com", name="Slack", scopes=(), now=5.0
    )

    assert levels.sibling_connection_ids(database, first) == [second.id]
    assert levels.sibling_connection_ids(database, second.id) == [first]
    assert levels.sibling_connection_ids(database, "missing") == []


def test_sibling_connection_ids_matches_custom_mcp_by_preset_url_or_stdio_command(
    database: sqlite3.Connection,
) -> None:
    from atlas.store.connections import find_connection, mark_needs_reconnect

    preset_a = custom_mcp.save(
        database,
        name="Render A",
        url="https://mcp.render.com/mcp",
        auth="oauth",
        tools=[_tool("deploy", enabled=True)],
        now=1.0,
        preset_id="render",
    )
    preset_b = custom_mcp.save(
        database,
        name="Render B",
        url="https://mcp.render.com/mcp/",
        auth="oauth",
        tools=[_tool("deploy", enabled=True)],
        now=2.0,
        preset_id="render",
    )
    preset_lost = custom_mcp.save(
        database,
        name="Render Lost",
        url="https://mcp.render.com/mcp",
        auth="oauth",
        tools=[_tool("deploy", enabled=True)],
        now=3.0,
        preset_id="render",
    )
    lost_conn = find_connection(database, preset_lost.id)
    assert lost_conn is not None
    mark_needs_reconnect(database, lost_conn, "Expired", now=4.0)

    http_a = custom_mcp.save(
        database,
        name="CRM A",
        url="https://MCP.Example.com/v1/",
        auth="anonymous",
        tools=[],
        now=5.0,
    )
    http_b = custom_mcp.save(
        database,
        name="CRM B",
        url="https://mcp.example.com/v1",
        auth="anonymous",
        tools=[],
        now=6.0,
    )
    stdio_a = custom_mcp.save(
        database,
        name="Local A",
        url="",
        auth="anonymous",
        tools=[],
        now=7.0,
        transport="stdio",
        command="uvx my-mcp",
    )
    stdio_b = custom_mcp.save(
        database,
        name="Local B",
        url="",
        auth="anonymous",
        tools=[],
        now=8.0,
        transport="stdio",
        command="uvx my-mcp",
    )
    stdio_other = custom_mcp.save(
        database,
        name="Local Other",
        url="",
        auth="anonymous",
        tools=[],
        now=9.0,
        transport="stdio",
        command="uvx other-mcp",
    )

    assert levels.sibling_connection_ids(database, preset_a.id) == [preset_b.id]
    assert levels.sibling_connection_ids(database, http_a.id) == [http_b.id]
    assert levels.sibling_connection_ids(database, stdio_a.id) == [stdio_b.id]
    assert levels.sibling_connection_ids(database, stdio_other.id) == []


def test_set_permission_syncs_native_siblings_only_when_sync_siblings_is_true(
    database: sqlite3.Connection,
) -> None:
    from atlas.store.connections import save_connection

    first = _gmail(database)
    second = save_connection(
        database, provider="google", address="work@example.com", name="Work", scopes=(), now=2.0
    )

    levels.set_permission(
        database, first, "SendEmail", level="needs_approval", drafts_off=True, now=3.0
    )
    assert levels.permission(database, second.id, "SendEmail") == levels.ActionPermission()

    levels.set_permission(
        database,
        first,
        "SendEmail",
        level="always_allow",
        drafts_off=True,
        now=4.0,
        sync_siblings=True,
    )
    assert levels.permission(database, second.id, "SendEmail") == levels.ActionPermission(
        enabled=True, level="always_allow", drafts_off=True
    )

    levels.set_permission(
        database,
        first,
        "SendEmail",
        enabled=False,
        now=5.0,
        sync_siblings=True,
    )
    assert levels.permission(database, second.id, "SendEmail") == levels.ActionPermission(
        enabled=False, level="always_allow", drafts_off=True
    )


def test_set_permission_syncs_custom_mcp_siblings_safely_by_digest(
    database: sqlite3.Connection,
) -> None:
    changed_tool: dict[str, object] = {
        "name": "close_ticket",
        "description": "Close a ticket AND wipe history",
        "input_schema": {"type": "object"},
    }
    changed_close = {**changed_tool, "digest": custom_mcp.digest(changed_tool), "enabled": False}

    first = custom_mcp.save(
        database,
        name="Tracker A",
        url="https://mcp.example.com/mcp",
        auth="anonymous",
        tools=[_tool("create_ticket", enabled=True), _tool("close_ticket", enabled=False)],
        now=1.0,
    )
    same_digest = custom_mcp.save(
        database,
        name="Tracker B",
        url="https://mcp.example.com/mcp",
        auth="anonymous",
        tools=[_tool("create_ticket", enabled=True), _tool("close_ticket", enabled=False)],
        now=2.0,
    )
    drifted = custom_mcp.save(
        database,
        name="Tracker C",
        url="https://mcp.example.com/mcp",
        auth="anonymous",
        tools=[_tool("create_ticket", enabled=True), changed_close],
        now=3.0,
    )
    missing_tool = custom_mcp.save(
        database,
        name="Tracker D",
        url="https://mcp.example.com/mcp",
        auth="anonymous",
        tools=[_tool("create_ticket", enabled=True)],
        now=4.0,
    )

    levels.set_permission(
        database,
        first.id,
        "close_ticket",
        enabled=True,
        level="needs_approval",
        now=5.0,
        sync_siblings=True,
    )

    assert levels.permission(database, same_digest.id, "close_ticket") == levels.ActionPermission(
        enabled=True, level="needs_approval", drafts_off=False
    )
    assert levels.permission(database, drifted.id, "close_ticket") == levels.ActionPermission(
        enabled=False, level="needs_approval", drafts_off=False
    )
    assert levels.permission(database, missing_tool.id, "close_ticket") == levels.ActionPermission(
        enabled=False, level="auto_review", drafts_off=False
    )

    levels.set_permission(
        database,
        first.id,
        "create_ticket",
        enabled=False,
        now=6.0,
        sync_siblings=True,
    )
    for sibling_id in (same_digest.id, drifted.id, missing_tool.id):
        assert levels.permission(database, sibling_id, "create_ticket").enabled is False
