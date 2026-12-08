"""Self-hosted own_app fallback for every 2-secret OAuth app (QuickBooks, Dropbox, Canva, Asana,
Copper, Dataverse, Zoho Books/CRM/Desk)."""

import pytest

from atlas.api.app import create_app
from atlas.integrations.providers import Providers
from tests.api.conftest import rep_client
from tests.api.finance_chat import switch_finance
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI

OWN_APP_PROVIDERS = (
    "dropbox",
    "canva",
    "asana",
    "copper",
    "dataverse",
    "zoho_books",
    "zoho_crm",
    "zoho_desk",
)


@pytest.mark.parametrize("provider", OWN_APP_PROVIDERS)
def test_self_hosted_app_offers_own_app_and_persists_saved_credentials(
    fake_openai: FakeOpenAI, provider: str
) -> None:
    app = create_app(openai=fake_openai.client(), providers=Providers())
    with rep_client(app) as client, client.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        listed = {c["id"]: c for c in rpc.call("connector.list")["connectors"]}
        tile = listed[provider]
        assert tile["offered"] is False
        assert tile["own_app"] is not None
        assert tile["own_app"]["kind"] == "client"
        assert tile["own_app"]["client_id"] is None
        assert tile["own_app"]["return_address"] == "http://testserver/oauth/callback"

        rpc.call(
            "connector.own_app.save",
            {"provider": provider, "client_id": f"{provider}-id", "client_secret": "top-secret"},
        )
        after = {c["id"]: c for c in rpc.call("connector.list")["connectors"]}[provider]
        assert after["offered"] is True
        assert after["own_app"]["client_id"] == f"{provider}-id"

    # Restarting the engine reloads the saved own_app credentials automatically.
    restarted = create_app(openai=fake_openai.client(), providers=Providers())
    with rep_client(restarted) as client, client.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        reloaded = {c["id"]: c for c in rpc.call("connector.list")["connectors"]}[provider]
        assert reloaded["offered"] is True
        assert reloaded["own_app"]["client_id"] == f"{provider}-id"

        rpc.call("connector.own_app.remove", {"provider": provider})
        removed = {c["id"]: c for c in rpc.call("connector.list")["connectors"]}[provider]
        assert removed["offered"] is False
        assert removed["own_app"]["client_id"] is None


def test_quickbooks_offers_own_app_when_finance_switched_on(
    fake_openai: FakeOpenAI,
) -> None:
    switch_finance(quickbooks=True)
    app = create_app(openai=fake_openai.client(), providers=Providers())
    with rep_client(app) as client, client.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        tile = {c["id"]: c for c in rpc.call("connector.list")["connectors"]}["quickbooks"]
        assert tile["offered"] is False
        assert tile["own_app"] is not None
        assert tile["own_app"]["kind"] == "client"
        assert tile["own_app"]["client_id"] is None
