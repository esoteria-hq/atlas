"""Microsoft Entra diagnosis and single-app minimal-scope fallback through SignIns."""

import sqlite3
from datetime import UTC, datetime
from urllib.parse import parse_qsl, urlsplit

import pytest

from atlas.api.sign_ins import Refused, Returned, SignIns
from atlas.integrations import microsoft
from atlas.integrations.providers import Providers
from atlas.sign_in_return import SignInReturn
from tests.fakes.fake_microsoft import CLIENT_ID, FakeMicrosoft

NOW = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)
BACK = SignInReturn("https://atlas.test/oauth/callback")


def _sign_ins(database: sqlite3.Connection, fake_microsoft: FakeMicrosoft) -> SignIns:
    return SignIns(
        database,
        Providers(fake_microsoft.provider()),
        profile="rowan",
        clock=lambda: NOW,
    )


def _state_from(url: str) -> str:
    return dict(parse_qsl(urlsplit(url).query))["state"]


@pytest.mark.anyio
async def test_microsoft_admin_consent_aadsts_surfaces_diagnosis_and_admin_link(
    database_in_memory: sqlite3.Connection,
) -> None:
    fake_ms = FakeMicrosoft()
    sign_ins = _sign_ins(database_in_memory, fake_ms)
    started = await sign_ins.start("microsoft", BACK)

    page = await sign_ins.finish(
        Returned(
            state=_state_from(started.url),
            error="access_denied",
            error_description="AADSTS650052: The app needs access to a service not subscribed.",
        )
    )

    assert page.status == 200
    assert page.eyebrow == "Not connected"
    assert page.heading == "Microsoft needs admin approval"
    assert "single app" in page.text.lower()
    assert page.link is not None
    parsed = urlsplit(page.link)
    assert (parsed.netloc, parsed.path) == (
        "login.microsoftonline.com",
        "/organizations/v2.0/adminconsent",
    )
    query = dict(parse_qsl(parsed.query))
    assert query["client_id"] == CLIENT_ID
    assert query["scope"] == "https://graph.microsoft.com/.default"
    assert sign_ins.problem is not None
    assert sign_ins.problem.text == page.text
    assert sign_ins.problem.admin_link == page.link


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("error", "description", "expected_phrase"),
    [
        (
            "invalid_grant",
            "AADSTS500200: User account is a personal Microsoft account.",
            "personal Microsoft account",
        ),
        (
            "interaction_required",
            "AADSTS53003: Access has been blocked by Conditional Access policies.",
            "Conditional Access",
        ),
        (
            "invalid_grant",
            "AADSTS50057: The user account is disabled.",
            "account is disabled",
        ),
    ],
)
async def test_microsoft_non_admin_aadsts_surfaces_clear_diagnosis_without_admin_link(
    database_in_memory: sqlite3.Connection,
    error: str,
    description: str,
    expected_phrase: str,
) -> None:
    fake_ms = FakeMicrosoft()
    sign_ins = _sign_ins(database_in_memory, fake_ms)
    started = await sign_ins.start("microsoft", BACK)

    page = await sign_ins.finish(
        Returned(
            state=_state_from(started.url),
            error=error,
            error_description=description,
        )
    )

    assert page.status == 200
    assert page.eyebrow == "Not connected"
    assert page.heading == "Microsoft couldn't connect"
    assert expected_phrase in page.text
    assert "Microsoft refused (" not in page.text
    assert page.link is None
    assert sign_ins.problem is not None
    assert sign_ins.problem.text == page.text
    assert sign_ins.problem.admin_link is None


@pytest.mark.anyio
async def test_plain_microsoft_access_denied_without_aadsts_preserves_declined_copy(
    database_in_memory: sqlite3.Connection,
) -> None:
    fake_ms = FakeMicrosoft()
    sign_ins = _sign_ins(database_in_memory, fake_ms)
    started = await sign_ins.start("microsoft", BACK)

    page = await sign_ins.finish(
        Returned(state=_state_from(started.url), error="access_denied", error_description="")
    )

    expected = (
        "Not connected: you said no on Microsoft's page or asked your IT admin to approve Atlas."
        " If you asked, press Connect again once they have."
    )
    assert page.text == expected
    assert page.link is None
    assert sign_ins.problem is not None
    assert sign_ins.problem.text == expected
    assert sign_ins.problem.admin_link is None


@pytest.mark.anyio
@pytest.mark.parametrize("scope_set", ("mail", "calendar", "files", "teams"))
async def test_microsoft_single_app_scope_set_narrows_consent_and_admin_links(
    database_in_memory: sqlite3.Connection, scope_set: str
) -> None:
    fake_ms = FakeMicrosoft()
    sign_ins = _sign_ins(database_in_memory, fake_ms)

    narrowed = await sign_ins.start("microsoft", BACK, settings={"scope_set": scope_set})
    narrowed_query = dict(parse_qsl(urlsplit(narrowed.url).query))
    assert narrowed_query["scope"].split() == list(microsoft.SINGLE_APP_SCOPES[scope_set])

    # Narrowing one flow does not mutate the provider for subsequent default flows.
    default_flow = await sign_ins.start("microsoft", BACK)
    default_query = dict(parse_qsl(urlsplit(default_flow.url).query))
    assert default_query["scope"].split() == list(microsoft.MICROSOFT_SCOPES)

    # If the single-app flow still hits admin consent, its admin link carries that scope set.
    page = await sign_ins.finish(
        Returned(
            state=narrowed_query["state"],
            error="access_denied",
            error_description="AADSTS90094: Admin approval required.",
        )
    )
    assert page.link is not None
    admin_query = dict(parse_qsl(urlsplit(page.link).query))
    assert admin_query["scope"] == " ".join(microsoft.SINGLE_APP_SCOPES[scope_set])


@pytest.mark.anyio
async def test_microsoft_single_app_finish_does_not_mark_unrequested_products_unticked(
    database_in_memory: sqlite3.Connection,
) -> None:
    fake_ms = FakeMicrosoft()
    fake_ms.accept_code(
        "mail-only-code",
        "rowan@contoso.com",
        name="Rowan K",
        scopes=list(microsoft.SINGLE_APP_SCOPES["mail"]),
    )
    sign_ins = _sign_ins(database_in_memory, fake_ms)
    started = await sign_ins.start("microsoft", BACK, settings={"scope_set": "mail"})

    page = await sign_ins.finish(Returned(code="mail-only-code", state=_state_from(started.url)))

    assert page.eyebrow == "Connected"
    assert page.kind == "connected"
    assert page.missing == ()
    assert "didn't tick" not in page.text


@pytest.mark.anyio
async def test_microsoft_invalid_settings_are_refused(
    database_in_memory: sqlite3.Connection,
) -> None:
    fake_ms = FakeMicrosoft()
    sign_ins = _sign_ins(database_in_memory, fake_ms)

    with pytest.raises(Refused, match="scope set"):
        await sign_ins.start("microsoft", BACK, settings={"scope_set": "invalid"})

    with pytest.raises(Refused, match="unknown_key"):
        await sign_ins.start("microsoft", BACK, settings={"unknown_key": "value"})
