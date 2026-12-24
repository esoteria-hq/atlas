"""20 Dec Grok Bot marketplace template plugin-ID mappings and full 97-template resolution."""

from __future__ import annotations

from contextlib import closing

import pytest

from atlas.marketplace_templates import load_catalog
from atlas.marketplace_templates.plugins import resolve_plugins
from atlas.store import connections
from atlas.store.db import connect

DEC20_BY_ID: list[tuple[str, str]] = [
    ("45893412", "google"),
    ("72724863", "salesforce"),
    ("77083000", "google_ads"),
    ("86150995", "google_analytics"),
    ("88758609", "google_search_console"),
    ("89009486", "expensify"),
    ("94862534", "dataverse"),
    ("86234694", "mixpanel"),
    ("89181669", "mcp-mail"),
    ("45893413", "google"),
    ("45893414", "google"),
    ("47662908", "google"),
    ("66339841", "google"),
    ("45893415", "google"),
    ("47662907", "google"),
]

DEC20_BY_NAME: list[tuple[str, str]] = [
    ("Google Docs", "google"),
    ("Salesforce in Grok Bot", "salesforce"),
    ("salesforce-headless-360", "salesforce"),
    ("Salesforce (Custom)", "salesforce"),
    ("Google Ads", "google_ads"),
    ("Google Analytics", "google_analytics"),
    ("Google Search Console", "google_search_console"),
    ("Expensify", "expensify"),
    ("Microsoft Dynamics 365 Sales", "dataverse"),
    ("Dynamics 365 Sales", "dataverse"),
    ("Mixpanel", "mixpanel"),
    ("Superhuman Mail", "mcp-mail"),
]

EXPECTED_UNRESOLVED_APPS = frozenset(
    {"Databricks SQL", "pstack", "Remotion", "HyperFrames by HeyGen"}
)


def _ensure_gsc_registered(monkeypatch: pytest.MonkeyPatch) -> None:
    if "google_search_console" not in connections.PROVIDER_NAMES:
        monkeypatch.setitem(
            connections.PROVIDER_NAMES, "google_search_console", "Google Search Console"
        )


@pytest.mark.parametrize(("plugin_id", "expected_connector"), DEC20_BY_ID)
def test_dec20_plugin_ids_resolve_to_expected_connectors(
    monkeypatch: pytest.MonkeyPatch, plugin_id: str, expected_connector: str
) -> None:
    _ensure_gsc_registered(monkeypatch)
    with closing(connect()) as db:
        [resolved] = resolve_plugins(
            db, [{"pluginId": plugin_id, "name": "Unknown Placeholder", "description": ""}]
        )

    assert resolved.atlas_connector_id == expected_connector
    assert resolved.status == "available"


@pytest.mark.parametrize(("name", "expected_connector"), DEC20_BY_NAME)
def test_dec20_plugin_names_resolve_to_expected_connectors(
    monkeypatch: pytest.MonkeyPatch, name: str, expected_connector: str
) -> None:
    _ensure_gsc_registered(monkeypatch)
    with closing(connect()) as db:
        [resolved] = resolve_plugins(db, [{"pluginId": "", "name": name, "description": ""}])

    assert resolved.atlas_connector_id == expected_connector
    assert resolved.status == "available"


def test_all_97_templates_resolve_google_sheets_legacy_and_known_plugins() -> None:
    catalog = load_catalog()
    assert len(catalog.templates) == 97

    legacy_sheets_templates: list[str] = []
    unresolved_names: set[str] = set()
    with closing(connect()) as db:
        for template in catalog.templates:
            entries = [
                {"pluginId": p.plugin_id, "name": p.name, "description": p.description}
                for p in template.plugins
            ]
            for resolved in resolve_plugins(db, entries):
                if resolved.plugin_id == "47662908":
                    legacy_sheets_templates.append(template.slug)
                    assert resolved.atlas_connector_id == "google"
                    assert resolved.status == "available"
                if resolved.status == "unavailable":
                    unresolved_names.add(resolved.name)

    assert len(legacy_sheets_templates) == 27
    assert unresolved_names <= EXPECTED_UNRESOLVED_APPS
