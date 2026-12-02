"""Any method from a provider's catalogue, called as its URL says, on that provider's hosts only."""

from typing import Any, cast
from urllib.parse import urlsplit

import httpx

from atlas.integrations.api_catalogue import Method
from atlas.integrations.errors import ProviderError, provider_error
from atlas.integrations.oauth import OAuthApp
from atlas.integrations.provider_catalogues import CATALOGUES

type Json = dict[str, Any]

CHANGED_SINCE_READ = (
    "The file changed after Atlas read it, so nothing was changed. Ask Atlas to read it again"
    " and redo the edit."
)


async def call(
    http: httpx.AsyncClient,
    access_token: str,
    app: OAuthApp,
    method: Method,
    url: str,
    query: Json,
    body: Json | None,
) -> Json:
    """The method's answer as JSON (empty for an answer with no body). Raises ProviderError, and
    ValueError for a URL off the provider's hosts."""
    parts = urlsplit(url)
    serves = CATALOGUES[app.provider].serves
    if parts.scheme != "https" or not serves(parts.hostname or "") or parts.port:
        raise ValueError(f"{url} is not a {app.name} API.")
    response = await http.request(
        method.http_method,
        url,
        params=query,
        json=body if method.http_method != "GET" else None,
        headers={"Authorization": f"Bearer {access_token}"},
    )
    if response.status_code == 400 and "revision" in response.text.lower():
        # An edit naming the revision it was worked out from, after the file changed.
        raise ProviderError("failed", CHANGED_SINCE_READ)
    if response.is_error:
        raise provider_error(app.name, response)
    if not response.content:
        return {}
    try:
        answer: object = response.json()
    except ValueError:
        return {"text": response.text}
    return cast(Json, answer) if isinstance(answer, dict) else {"items": answer}
