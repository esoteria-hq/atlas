"""Verify one Twilio SMS number and authenticate legacy form webhook evidence."""

import base64
import hashlib
import hmac
import math
import re
from collections.abc import Mapping
from typing import Any, cast
from urllib.parse import parse_qsl

import httpx

from atlas.apps import App
from atlas.integrations import api_apps, api_responses
from atlas.integrations.errors import ProviderError
from atlas.integrations.keys import KeyAccount, KeyRefused

_ACCOUNT = re.compile(r"AC[0-9a-fA-F]{32}\Z")
_KEY = re.compile(r"SK[0-9a-fA-F]{32}\Z")
_PHONE = re.compile(r"\+[1-9][0-9]{1,14}\Z")
_MESSAGE = re.compile(r"SM[0-9a-fA-F]{32}\Z")


def _settings(settings: Mapping[str, str]) -> tuple[str, str, str]:
    account, api_key, number = (
        settings.get(k, "") for k in ("account_sid", "api_key_sid", "from_number")
    )
    if (
        not _ACCOUNT.fullmatch(account)
        or not _KEY.fullmatch(api_key)
        or not _PHONE.fullmatch(number)
    ):
        raise KeyRefused("Use an AC Account SID, SK API Key SID and E.164 SMS number.")
    return account, api_key, number


async def check_key(
    app: App, http: httpx.AsyncClient, key: str, settings: Mapping[str, str]
) -> KeyAccount:
    """Require exactly one SMS-capable phone record owned by the selected account."""
    account, _, number = _settings(settings)
    try:
        answer = await api_apps.run(app, http, key, "get_sender", {}, settings)
    except (ProviderError, httpx.HTTPError) as error:
        raise KeyRefused(
            "Twilio could not verify this key and SMS number. Check their account and permissions."
        ) from error
    rows = answer.get("incoming_phone_numbers")
    if not isinstance(rows, list):
        raise KeyRefused("Twilio did not verify this number. Nothing was stored.")
    matched: list[dict[str, Any]] = [
        row
        for value in cast(list[object], rows)
        if isinstance(value, dict)
        and (row := cast(dict[str, Any], value))
        and row.get("account_sid") == account
        and row.get("phone_number") == number
        and isinstance(row.get("capabilities"), dict)
        and row["capabilities"].get("sms") is True
    ]
    if len(matched) != 1:
        raise KeyRefused("Twilio did not verify an SMS-capable number in that account.")
    return KeyAccount(f"{account}:{number}", f"Twilio {number}", number)


async def verify_private(
    http: httpx.AsyncClient,
    _key: str,
    settings: Mapping[str, str],
    secrets: Mapping[str, str],
) -> None:
    """Verify the callback Auth Token at its bound account; keep the account body private."""
    account, _, _ = _settings(settings)
    token = secrets.get("webhook_auth_token", "")
    if not token:
        raise KeyRefused("Provide the account Auth Token to verify Twilio callbacks.")
    auth = base64.b64encode(f"{account}:{token}".encode()).decode()
    try:
        response = await api_responses.bounded_request(
            http,
            "GET",
            f"https://api.twilio.com/2010-04-01/Accounts/{account}.json",
            params=httpx.QueryParams(),
            headers={"Authorization": f"Basic {auth}"},
            content=None,
            maximum=65536,
        )
        answer: object = response.json()
        data = cast(dict[str, Any], answer) if isinstance(answer, dict) else {}
        if (
            response.status_code != 200
            or data.get("sid") != account
            or data.get("status") != "active"
        ):
            raise KeyRefused(
                "Twilio did not verify this account Auth Token for the active account."
            )
    except (httpx.HTTPError, ValueError, ProviderError) as error:
        raise KeyRefused("Twilio could not verify the private account Auth Token.") from error


async def before_call(
    app: App,
    _http: httpx.AsyncClient,
    _key: str,
    action: str,
    arguments: dict[str, Any],
    settings: Mapping[str, str],
) -> None:
    """Bind list direction to the selected number after validating the public input schema."""
    if app.id != "twilio":
        return
    try:
        _, _, number = _settings(settings)
    except KeyRefused as error:
        raise ProviderError("needs_reconnect", str(error)) from error
    if action == "list_messages":
        arguments["From"] = number
    elif action == "list_received_messages":
        arguments["To"] = number


def validate_answer(action: str, answer: dict[str, Any], settings: Mapping[str, str]) -> None:
    """Reject messages from another account, number or unsupported messaging channel."""
    if action not in {"list_messages", "list_received_messages", "get_message", "send_message"}:
        return
    rows = answer.get("messages") if action.startswith("list_") else [answer]
    if not isinstance(rows, list):
        raise ProviderError("failed", "Twilio did not return a message list.")
    for value in cast(list[object], rows):
        row = cast(dict[str, Any], value) if isinstance(value, dict) else {}
        sender, recipient = row.get("from", ""), row.get("to", "")
        selected = settings.get("from_number")
        same_number = sender == selected or recipient == selected
        if action == "list_messages":
            same_number = sender == selected
        elif action == "list_received_messages":
            same_number = recipient == selected
        if (
            row.get("account_sid") != settings.get("account_sid")
            or not same_number
            or not isinstance(sender, str)
            or not _PHONE.fullmatch(sender)
            or not isinstance(recipient, str)
            or not _PHONE.fullmatch(recipient)
            or not _MESSAGE.fullmatch(str(row.get("sid", "")))
            or row.get("num_media", "0") not in ("0", 0)
        ):
            raise ProviderError(
                "not_allowed",
                "Twilio returned a message outside this account's selected SMS number.",
                uncertain=action == "send_message",
            )


def _form(raw: bytes) -> list[tuple[str, str]]:
    if len(raw) > 262144:
        raise ValueError("Callback too large")
    return parse_qsl(
        raw.decode("utf-8"),
        keep_blank_values=True,
        strict_parsing=True,
        errors="strict",
        max_num_fields=100,
    )


def verify_signature(
    url: str, rawbody: bytes, headers: Mapping[str, str], secrets: Mapping[str, str]
) -> bool:
    """Validate the exact callback URL and all legacy form multivalues with the Auth Token."""
    lowered = {name.lower(): value for name, value in headers.items()}
    if (
        lowered.get("content-type", "").split(";", 1)[0].strip().lower()
        != "application/x-www-form-urlencoded"
    ):
        return False
    token, signature = secrets.get("webhook_auth_token", ""), lowered.get("x-twilio-signature", "")
    if not token or not signature:
        return False
    try:
        pairs = _form(rawbody)
        values: dict[str, set[str]] = {}
        for name, value in pairs:
            values.setdefault(name, set()).add(value)
        signed = url + "".join(
            name + value for name in sorted(values) for value in sorted(values[name])
        )
        expected = base64.b64encode(
            hmac.new(token.encode(), signed.encode(), hashlib.sha1).digest()
        )
        return hmac.compare_digest(expected, signature.encode("ascii"))
    except (ValueError, UnicodeError):
        return False


def events(rawbody: bytes) -> list[dict[str, Any]]:
    """Normalize signed SMS evidence; refuse ambiguous identity or unsupported channel data."""
    pairs = _form(rawbody)
    names = [name for name, _ in pairs]
    critical = {"AccountSid", "MessageSid", "From", "To", "Body", "MessageStatus", "SmsStatus"}
    if any(names.count(name) > 1 for name in critical):
        raise ValueError("Ambiguous Twilio callback")
    data = dict(pairs)
    account, message = data.get("AccountSid", ""), data.get("MessageSid", "")
    if not _ACCOUNT.fullmatch(account) or not _MESSAGE.fullmatch(message):
        raise ValueError("Unrecognized Twilio SMS identity")
    status = data.get("MessageStatus") or data.get("SmsStatus", "")
    if not status or data.get("NumMedia", "0") != "0":
        raise ValueError("This callback is not supported SMS evidence")
    for name in ("From", "To"):
        if data.get(name) and not _PHONE.fullmatch(data[name]):
            raise ValueError("This callback uses an unsupported messaging channel")
    direction = "inbound" if status in {"received", "receiving"} else "status"
    try:
        stamp = float(data.get("Timestamp", ""))
        provider_time = stamp if math.isfinite(stamp) and stamp > 0 else None
    except ValueError:
        provider_time = None
    return [
        {
            "provider": "twilio",
            "account_sid": account,
            "message_id": message,
            "direction": direction,
            "status": status,
            "provider_time": provider_time,
            "from": data.get("From", ""),
            "to": data.get("To", ""),
            "body": data.get("Body", ""),
            "error": data.get("ErrorCode", "") or data.get("ErrorMessage", ""),
            "num_media": 0,
        }
    ]
