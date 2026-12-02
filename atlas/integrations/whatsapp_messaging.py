"""Bind WhatsApp sends to one verified business phone and an approved template snapshot."""

import re
from collections.abc import Mapping
from typing import Any, cast

import httpx

from atlas.apps import App
from atlas.integrations import api_request_identity, api_responses
from atlas.integrations.errors import ProviderError
from atlas.integrations.keys import KeyAccount, KeyRefused

_BASE = "https://graph.facebook.com/v26.0"
_NUMBER = re.compile(r"[0-9]{1,32}\Z")


def _settings(settings: Mapping[str, str]) -> tuple[str, str, str]:
    values = tuple(settings.get(name, "") for name in ("waba", "phone", "app_id"))
    if any(not _NUMBER.fullmatch(value) for value in values):
        raise KeyRefused("Use numeric WhatsApp business account, phone and Meta app IDs.")
    return cast(tuple[str, str, str], values)


async def _read(
    http: httpx.AsyncClient, token: str, path: str, query: Mapping[str, str | int]
) -> dict[str, Any]:
    response = await api_responses.bounded_request(
        http,
        "GET",
        _BASE + path,
        params=httpx.QueryParams(query),
        headers={"Authorization": "Bearer " + token},
        content=None,
        maximum=2_000_000,
    )
    try:
        raw: object = response.json()
    except ValueError as error:
        raise ProviderError("failed", "Meta did not return a JSON result.") from error
    if response.status_code != 200 or not isinstance(raw, dict) or "error" in raw:
        raise ProviderError(
            "failed",
            "Meta did not verify this account, app or template.",
            status=response.status_code,
        )
    return cast(dict[str, Any], raw)


async def _pages(
    http: httpx.AsyncClient, token: str, path: str, query: Mapping[str, str | int] | None = None
) -> list[dict[str, Any]]:
    collected: list[dict[str, Any]] = []
    params = {"limit": 100, **(query or {})}
    for _ in range(5):
        result = await _read(http, token, path, params)
        data = result.get("data")
        if not isinstance(data, list) or any(
            not isinstance(row, dict) for row in cast(list[object], data)
        ):
            raise ProviderError("failed", "Meta did not return a supported bounded list.")
        collected.extend(cast(list[dict[str, Any]], data))
        paging: object = result.get("paging") or {}
        if not isinstance(paging, dict) or not cast(dict[str, Any], paging).get("next"):
            return collected
        cursors: object = cast(dict[str, Any], paging).get("cursors") or {}
        after: object = (
            cast(dict[str, Any], cursors).get("after") if isinstance(cursors, dict) else None
        )
        if (
            not isinstance(after, str)
            or not after
            or len(after) > 1000
            or params.get("after") == after
        ):
            raise ProviderError("failed", "Meta did not return a usable continuation cursor.")
        params = {**params, "after": after}
    raise ProviderError(
        "failed",
        "This account list exceeds Atlas's bounded verification. Narrow the selected account.",
    )


async def check_key(
    _app: App, http: httpx.AsyncClient, key: str, settings: Mapping[str, str]
) -> KeyAccount:
    """Verify phone membership with reads only; never follow token-bearing provider next URLs."""
    waba, phone, _ = _settings(settings)
    try:
        phones = await _pages(http, key, f"/{waba}/phone_numbers")
        matches = [row for row in phones if row.get("id") == phone]
        if len(matches) != 1:
            raise KeyRefused("Meta did not verify this phone in the selected business account.")
        selected = matches[0]
        return KeyAccount(
            f"{waba}:{phone}",
            str(selected.get("verified_name") or phone),
            str(selected.get("display_phone_number") or phone),
        )
    except (ProviderError, httpx.HTTPError, ValueError) as error:
        raise KeyRefused(
            "Meta could not verify this business account and phone. Check the token and IDs."
        ) from error


async def verify_private(
    http: httpx.AsyncClient, key: str, settings: Mapping[str, str], secrets: Mapping[str, str]
) -> None:
    """Verify the App Secret and its existing WABA subscription without changing Meta setup."""
    waba, _, app_id = _settings(settings)
    secret = secrets.get("app_secret", "")
    if not secret:
        raise KeyRefused("Provide the dedicated Meta app's App Secret.")
    try:
        app = await _read(http, f"{app_id}|{secret}", f"/{app_id}", {"fields": "id"})
        subscribed = await _pages(http, key, f"/{waba}/subscribed_apps")
        if app.get("id") != app_id or not any(
            isinstance(row.get("whatsapp_business_api_data"), dict)
            and row["whatsapp_business_api_data"].get("id") == app_id
            for row in subscribed
        ):
            raise KeyRefused("This Meta app must already be subscribed to the selected WABA.")
    except (ProviderError, httpx.HTTPError, ValueError) as error:
        raise KeyRefused(
            "Meta could not verify this App Secret and existing WABA subscription."
        ) from error


async def before_call(
    http: httpx.AsyncClient,
    key: str,
    action: str,
    arguments: dict[str, Any],
    settings: Mapping[str, str],
) -> None:
    """Recheck approved text templates and their exact reviewed text immediately before sending."""
    waba, _, _ = _settings(settings)
    if action in {"send_text", "send_template"}:
        api_request_identity.idempotency_key()
        api_request_identity.connection_id()
    if action == "send_text" and arguments.get("to") != api_request_identity.whatsapp_recipient():
        raise ProviderError(
            "not_allowed",
            "This text needs a verified inbound customer-service window for its recipient.",
        )
    if action != "send_template":
        return
    template = cast(dict[str, Any], arguments["template"])
    rows = await _pages(http, key, f"/{waba}/message_templates", {"name": template["name"]})
    matched = [
        row
        for row in rows
        if row.get("name") == template["name"]
        and row.get("language") == template["language"]["code"]
    ]
    if len(matched) != 1 or matched[0].get("status") != "APPROVED":
        raise ProviderError(
            "not_allowed",
            "The selected template is no longer approved in this account and language.",
        )
    components = matched[0].get("components")
    if components != arguments["expected_components"]:
        raise ProviderError(
            "not_allowed",
            "The template text changed after review. Read it again and prepare a new message.",
        )
    _template_parameters(cast(list[dict[str, Any]], components), template.get("components", []))


def _template_parameters(expected: list[dict[str, Any]], supplied: list[dict[str, Any]]) -> None:
    kinds = [row.get("type") for row in expected]
    sent = [row.get("type") for row in supplied]
    if len(kinds) != len(set(kinds)) or len(sent) != len(set(sent)):
        raise ProviderError("not_allowed", "Duplicate template components are not supported.")
    wanted: dict[str, int] = {}
    for component in expected:
        kind, text = component.get("type"), component.get("text")
        if (
            kind not in {"HEADER", "BODY", "FOOTER"}
            or not isinstance(text, str)
            or component.get("format", "TEXT") != "TEXT"
        ):
            raise ProviderError(
                "not_allowed",
                "Only approved text templates without buttons or media are supported.",
            )
        placeholders = {int(number) for number in re.findall(r"\{\{([0-9]+)\}\}", text)}
        if "{{" in re.sub(r"\{\{[0-9]+\}\}", "", text) or placeholders != set(
            range(1, len(placeholders) + 1)
        ):
            raise ProviderError(
                "not_allowed",
                "This template needs an unsupported named or nonsequential parameter.",
            )
        if placeholders:
            if kind == "FOOTER":
                raise ProviderError("not_allowed", "Footer parameters are not supported.")
            wanted[kind.lower()] = len(placeholders)
    actual = {str(row["type"]): len(row["parameters"]) for row in supplied if row.get("parameters")}
    if actual != wanted or any(not row.get("parameters") for row in supplied):
        raise ProviderError("not_allowed", "Supply each template's exact ordered text parameters.")


def validate_answer(action: str, answer: dict[str, Any]) -> None:
    """A successful submission proves acceptance only; delivery comes from signed status events."""
    if "error" in answer:
        raise ProviderError("failed", "Meta reported a failed operation.")
    if action in {"send_text", "send_template"}:
        raw: object = answer.get("messages")
        if not isinstance(raw, list):
            raise ProviderError(
                "failed", "Meta did not confirm an accepted message ID.", uncertain=True
            )
        messages = cast(list[object], raw)
        single = (
            cast(dict[str, Any], messages[0])
            if len(messages) == 1 and isinstance(messages[0], dict)
            else {}
        )
        if not isinstance(single.get("id"), str) or not single["id"]:
            raise ProviderError(
                "failed",
                "Meta did not confirm an accepted message ID. Check before retrying.",
                uncertain=True,
            )
