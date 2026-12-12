"""Each provider's OAuth client as the key file holds it, set where the engine reads secrets."""

import pytest

from atlas.native_connectors import NATIVE_CONNECTORS

# Each provider's client ID and secret (and Link's publishable key), by the names the key file
# holds them under: each native connector's, as its entry names them, and the apps'.
CLIENT_SECRETS = {
    **{c.id: c.secrets for c in NATIVE_CONNECTORS if c.secrets is not None},
    "dataverse": ("ATLAS_DATAVERSE_CLIENT_ID", "ATLAS_DATAVERSE_CLIENT_SECRET"),
    "zoho_crm": ("ATLAS_ZOHO_CRM_CLIENT_ID", "ATLAS_ZOHO_CRM_CLIENT_SECRET"),
    "zoho_desk": ("ATLAS_ZOHO_DESK_CLIENT_ID", "ATLAS_ZOHO_DESK_CLIENT_SECRET"),
    "zoho_books": ("ATLAS_ZOHO_BOOKS_CLIENT_ID", "ATLAS_ZOHO_BOOKS_CLIENT_SECRET"),
    # The app Esoteria registers with Copper (the apps table's `EsoteriasApp`).
    "copper": ("ATLAS_COPPER_CLIENT_ID", "ATLAS_COPPER_CLIENT_SECRET"),
    # The MCP app Esoteria registers with Asana (the apps table's `McpRoute.client`).
    "asana": ("ATLAS_ASANA_CLIENT_ID", "ATLAS_ASANA_CLIENT_SECRET"),
    # The app Esoteria registers in Dropbox's App Console (the apps table's `McpRoute.client`).
    "dropbox": ("ATLAS_DROPBOX_CLIENT_ID", "ATLAS_DROPBOX_CLIENT_SECRET"),
    # The app Esoteria registers in Canva's Developer Portal (the apps table's `McpRoute.client`).
    "canva": ("ATLAS_CANVA_CLIENT_ID", "ATLAS_CANVA_CLIENT_SECRET"),
    # DocuSign MCP, X public PKCE MCP, and LinkedIn Publish OAuth apps.
    "docusign": ("ATLAS_DOCUSIGN_CLIENT_ID", "ATLAS_DOCUSIGN_CLIENT_SECRET"),
    "x": ("ATLAS_X_CLIENT_ID",),
    "linkedin_publish": ("ATLAS_LINKEDIN_CLIENT_ID", "ATLAS_LINKEDIN_CLIENT_SECRET"),
}


def hold_clients(monkeypatch: pytest.MonkeyPatch, *providers: str) -> None:
    """The key file holds these providers' clients (every provider's when none is named)."""
    for provider in providers or CLIENT_SECRETS:
        for name in CLIENT_SECRETS[provider]:
            monkeypatch.setenv(name, f"{name.lower()}-value")
