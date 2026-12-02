"""Keep credential values out of sales API results without hiding business identifiers."""

import re
from typing import Any, cast

from atlas.text_security import redact

type Json = dict[str, Any]

_SECRETS = frozenset(
    {
        "api_key",
        "apikey",
        "apiKey",
        "access_token",
        "refresh_token",
        "token",
        "password",
        "smtp_password",
        "imap_password",
        "client_secret",
        "secret",
        "secret_token",
    }
)


def without_secrets(value: Any, *, credentials: bool = True) -> Any:
    if isinstance(value, dict):
        return {
            k: without_secrets(v, credentials=credentials)
            for k, v in cast(Json, value).items()
            if not _secret_field(k, credentials=credentials)
        }
    if isinstance(value, str):
        return redact(value)
    return (
        [without_secrets(v, credentials=credentials) for v in cast(list[Any], value)]
        if isinstance(value, list)
        else value
    )


def _secret_field(name: str, *, credentials: bool) -> bool:
    field = name.removesuffix("__c")
    normalized = re.sub(r"[^a-z0-9]", "", field.lower())
    return (
        name in _SECRETS
        or (credentials and normalized == "key")
        or normalized
        in {
            "authorization",
            "cookie",
            "setcookie",
            "token",
            "accesstoken",
            "refreshtoken",
            "idtoken",
            "signedaccesstoken",
            "accounttoken",
            "authtoken",
            "bearertoken",
            "sessiontoken",
            "csrftoken",
            "xsrftoken",
            "verificationtoken",
            "securitytoken",
        }
        or normalized.endswith("apikey")
        or "password" in normalized
        or "secret" in normalized
    )
