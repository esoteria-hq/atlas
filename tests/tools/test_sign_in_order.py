"""The sign-in order every sign-in tool tells the model, Grok Bot's: a value the user sent in chat,
already signed in, a Vault login, a connected password manager, a mailed code, the Secure Form, and
Take over last, for what a form can't do; Google and Microsoft through their connection
(.scratch/cloud-computer-grok/spec.md, Sign-in order)."""

import base64

import pytest

from atlas.tools.registry import assemble_tools
from tests.api.cloud_computers import name_cloud_computer

SIGN_IN_TOOLS = (
    "RequestTakeOver",
    "FillVaultLogin",
    "UsePasswordManager",
    "EnterSignInCode",
    "RequestUserForm",
)
# Each step of the order as the descriptions name it, first to last.
STEPS = (
    "a value the user sent in this chat",
    "already signed in",
    "FillVaultLogin",
    "UsePasswordManager",
    "EnterSignInCode",
    "RequestUserForm",
    "Take over",
)


@pytest.fixture(autouse=True)
def everything_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    name_cloud_computer()
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())


def _descriptions() -> dict[str, str]:
    chat, chat_catalog = assemble_tools("chat")
    browser, browser_catalog = assemble_tools("child")
    return {
        str(tool["name"]): str(tool.get("description", ""))
        for tool in [*chat_catalog, *chat, *browser_catalog, *browser]
    }


def test_a_chat_offers_the_vault_login_fill_beside_the_secure_form() -> None:
    # A chat sends only its 21 always-sent tools; the sign-in tools are in its catalog.
    tools, catalog = assemble_tools("chat")

    assert {"ListVaultEntries", "FillVaultLogin", "RequestUserForm"} <= {
        tool["name"] for tool in [*tools, *catalog]
    }


@pytest.mark.parametrize("name", SIGN_IN_TOOLS)
def test_every_sign_in_tool_gives_grok_bots_order(name: str) -> None:
    words = _descriptions()[name]

    position = 0
    for step in STEPS:
        position = words.find(step, position)
        assert position != -1, f"{step!r} is missing or out of order"


def test_take_over_is_last_and_only_for_what_a_form_cant_do() -> None:
    words = _descriptions()["RequestTakeOver"]

    assert "For any sign-in" not in words
    for case in (
        "single sign-on",
        "passkey",
        "approval on another device",
        "QR code",
        "3-D Secure",
        "captcha you tried",
        "refused the Secure Form",
        "the user prefers",
    ):
        assert case in words, case


@pytest.mark.parametrize("name", SIGN_IN_TOOLS)
def test_a_site_of_an_app_atlas_can_connect_is_read_through_its_connection(name: str) -> None:
    # Live 2026-11-07 a check signed out of GitHub asked the user to Take over; every app Atlas
    # can connect, not only Google and Microsoft, is read through its connection
    # (`atlas.tools.connect_first`).
    words = _descriptions()[name]

    assert "read through its connection instead, never signed in to in the browser" in words
    assert "GitHub, HubSpot, Salesforce, Notion, Google, Microsoft" in words
    assert "AskToConnect" in words
    assert '"This browser or app may not be secure"' in words
