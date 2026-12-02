"""Disposable nine-API UI with scripted supplier HTTP and no live credentials or model."""

import argparse
import sys
from pathlib import Path

import httpx
import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from fixture_model import scripted_model  # beside this file, on the script's path

from atlas import paths
from atlas.api.app import create_app
from atlas.integrations.oauth import OAuthApp
from atlas.integrations.providers import Provider, Providers
from atlas.integrations.zoho_books import books_app
from tests.api.test_ws_dataverse import DataverseVendor, dataverse_providers
from tests.api.test_ws_mail_knowledge_apis import MailKnowledgeApis, mail_knowledge_providers
from tests.api.test_ws_research_api_connectors import ResearchApis, research_providers
from tests.api.test_ws_twilio_messaging import TwilioApi, twilio_providers
from tests.api.test_ws_whatsapp_api import MetaApi
from tests.api.test_ws_zoho_books import BooksVendor


def app_factory():
    home = paths.atlas_home().resolve()
    if home.name != "home" or home.parent.parent != Path(__file__).resolve().parents[3] / ".verify":
        raise ValueError("This fixture requires a disposable verify-atlas profile.")
    paths.config_file().write_text("messaging:\n  public_url: https://atlas.acme.test\n")
    groups = (
        research_providers(ResearchApis()),
        mail_knowledge_providers(MailKnowledgeApis()),
        twilio_providers(TwilioApi()),
        dataverse_providers(DataverseVendor()),
    )
    configured = [
        provider
        for group in groups
        for name in ("exa", "apify", "bright_data", "agentmail", "glean", "twilio", "dataverse")
        if (provider := group.get(name)) is not None
    ]
    configured.extend(
        (
            Provider(
                OAuthApp("whatsapp_business", "WhatsApp Business", "", "", "", "", ()),
                httpx.AsyncClient(transport=httpx.MockTransport(MetaApi().answer)),
            ),
            Provider(
                books_app("books-client", "books-secret"),
                httpx.AsyncClient(transport=httpx.MockTransport(BooksVendor().answer)),
            ),
        )
    )
    model = scripted_model()
    return create_app(
        providers=Providers(*configured),
        openai=model.client(),
        learn_your_voice=False,
        run_briefs=False,
        own_work={"page_changes"},
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    args = parser.parse_args()
    uvicorn.run(app_factory(), host="127.0.0.1", port=args.port, access_log=False)
