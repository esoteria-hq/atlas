"""Monitoring capability is visible through the profile's public socket."""

from fastapi.testclient import TestClient

from tests.api.rpc import Rpc
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_openai import FakeOpenAI


def test_rep_can_see_which_apps_tell_atlas_without_confusing_them_with_connections(
    rpc: Rpc,
) -> None:
    result = rpc.call("source.list")
    sources = {source["provider"]: source for source in result["catalogue"]}
    assert len(sources) == 112
    assert {
        "zoho_crm",
        "zoho_desk",
        "firecrawl",
        "mailgun",
        "exa",
        "apify",
        "bright_data",
        "agentmail",
        "twilio",
        "whatsapp_business",
        "dataverse",
        "glean",
        "zoho_books",
        "bigquery",
        "snowflake",
        "shopify",
        "google_analytics",
        "google_search_console",
        "google_ads",
        "meta_ads",
        "square",
        "instagram",
        "plaid",
        "mixpanel",
        "box",
        "zoom",
        "workday",
    } <= sources.keys()
    assert sources["custom_mcp"]["transport"] == "none"
    assert sources["custom_mcp"]["products"] == []
    assert "No background monitoring" in sources["custom_mcp"]["reason"]
    tells = {provider for provider, source in sources.items() if source["transport"] == "push"}
    assert tells == {"google", "microsoft", "slack", "linear", "github"}
    assert {source["transport"] for source in sources.values()} == {"push", "none"}
    assert all(source["reason"] for source in sources.values())
    assert result["connections"] == []


def test_each_source_describes_product_events_reads_permissions_and_setup_gaps(rpc: Rpc) -> None:
    sources = {entry["provider"]: entry for entry in rpc.call("source.list")["catalogue"]}
    for source in sources.values():
        assert source["details"], source["provider"]
        for product in source["details"]:
            assert product["product"]
            assert product["grants"]
            assert product["reads"]
            assert product["setup"]
            assert product["gaps"]
            assert product["verification"] in {"documented", "on_demand"}
            if source["transport"] == "none":
                assert product["events"] == []
    gmail = next(entry for entry in sources["google"]["details"] if entry["product"] == "Gmail")
    assert "ReadEmailThread" in gmail["reads"]
    assert any("gmail.readonly" in grant for grant in gmail["grants"])
    linear = sources["linear"]["details"][0]
    assert linear["events"] == ["issue.create", "issue.update"]
    assert linear["verification"] == "documented"
    assert sources["hunter"]["details"][0]["verification"] == "on_demand"
    assert sources["imessage"]["details"][0]["verification"] == "on_demand"


def test_a_device_lists_only_selected_sources_its_platform_supports(
    rpc: Rpc,
    client: TestClient,
) -> None:
    from contextlib import closing

    from atlas.store import device_watches, devices
    from atlas.store.db import connect
    from tests.api.fake_mac import mac_on_the_line

    with mac_on_the_line(client, "apple_notes", "imessage"):
        assert rpc.call("source.list")["connections"] == []
    every = ["apple_notes", "imessage", "mac_files", "obsidian"]
    with closing(connect()) as database:
        devices.seen(database, "pc-1", name="PC", platform="windows", connectors=every, now=1)
        for device_id, connector in [
            ("pc-1", "obsidian"),
            ("pc-1", "apple_notes"),
            ("mac-1", "apple_notes"),
            ("mac-1", "mac_files"),
        ]:
            device_watches.save(
                database, device_id, connector, "Deal.md", "key", True, None, None, None, 1
            )
    rows = {
        (row["connection_id"], row["provider"]): row
        for row in rpc.call("source.list")["connections"]
    }
    assert set(rows) == {("pc-1", "obsidian"), ("mac-1", "apple_notes"), ("mac-1", "mac_files")}
    assert rows[("mac-1", "apple_notes")]["state"] == "unavailable"
    assert "offline" in rows[("mac-1", "apple_notes")]["reason"].lower()
    assert "switched off" in rows[("mac-1", "mac_files")]["reason"].lower()


def test_workspace_inventory_lists_only_the_products_that_tell_atlas(rpc: Rpc) -> None:
    sources = {entry["provider"]: entry for entry in rpc.call("source.list")["catalogue"]}
    google = {entry["product"]: entry for entry in sources["google"]["details"]}
    assert set(google) == {"Gmail", "Calendar", "Drive"}
    assert all(entry["events"] for entry in google.values())
    microsoft = {entry["product"]: entry for entry in sources["microsoft"]["details"]}
    assert set(microsoft) == {"Outlook", "Calendar", "OneDrive", "SharePoint", "Teams"}
    assert all(entry["verification"] == "documented" for entry in microsoft.values())


def test_atlas_can_inspect_a_filtered_source_inventory_without_claiming_it_is_installed(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
) -> None:
    import json

    from tests.fakes.fake_openai import ToolCall

    fake_openai.reply(ToolCall("GetConnectorStatus", {"provider": "google"}))
    fake_openai.reply("Gmail push needs setup; connecting alone does not install it.")
    rpc.submit(
        rpc.call("session.create")["session_id"], "Check what my Google products can monitor."
    )
    output = next(
        json.loads(part["output"])
        for part in reversed(fake_openai.requests[-1]["input"])
        if part.get("type") == "function_call_output"
    )
    assert "catalogue" in output, output
    assert [source["provider"] for source in output["catalogue"]] == ["google"]
    assert output["connections"] == []
    assert any(product["product"] == "Gmail" for product in output["catalogue"][0]["details"])
    assert "permission" in output["meaning"].lower()


def test_workspace_lookup_products_do_not_offer_uninstalled_change_streams(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_microsoft: FakeMicrosoft
) -> None:
    from tests.api.google_accounts import connect_google, connect_microsoft
    from tests.fakes.fake_google import EARLIER_SCOPES

    connect_google(rpc, browser, fake_google, "user@acme.com", scopes=EARLIER_SCOPES)
    connect_microsoft(rpc, browser, fake_microsoft, "rep@contoso.com")
    health = rpc.call("source.list")["connections"]
    selected = [
        entry
        for entry in health
        if entry["product"] in {"Contacts", "Tasks", "Forms", "To Do", "OneNote"}
    ]
    assert {entry["product"] for entry in selected} >= {"Contacts", "Tasks", "To Do", "OneNote"}
    assert all(entry["state"] == "none" for entry in selected), selected


def test_products_that_never_tell_atlas_are_named_as_read_while_it_works(rpc: Rpc) -> None:
    sources = {entry["provider"]: entry for entry in rpc.call("source.list")["catalogue"]}
    microsoft = sources["microsoft"]["reason"]
    for name in ["Contacts", "To Do", "OneNote"]:
        assert name in microsoft, name
    assert "don't tell atlas" in microsoft.lower()
    assert sources["google"]["reason"] == (
        "Gmail, Calendar and Drive tell Atlas the moment something changes, set up as you connect."
    )
