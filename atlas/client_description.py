"""Esoteria's client description: Atlas described as a sign-in client (a client ID metadata
document, as the MCP authorization spec takes it), for a sign-in server that registers no clients
but reads one's description at its address
(docs/adr/2026-10-12-the-gateway-publishes-atlass-client-description.md).
"""

from urllib.parse import urlsplit

from atlas import sign_in_return

PATH = "/oauth/client.json"


def address(public_url: str) -> str:
    """Where the client description of the server at `public_url` is served: Atlas's client id."""
    return public_url + PATH


def description(public_url: str) -> dict[str, object]:
    """The client description served at `address(public_url)`: a public client (no secret, PKCE)
    that returns only to the sign-in's return on that host, and refreshes its tokens."""
    return {
        "client_id": address(public_url),
        "client_name": "Atlas",
        "redirect_uris": [public_url + sign_in_return.PATH],
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "token_endpoint_auth_method": "none",
    }


def address_for(return_address: str) -> str | None:
    """The address of the client description that names `return_address`; None where none does:
    a return address that isn't https (a sign-in server reads a description over https only, so
    an engine reached without the gateway has none) or isn't the sign-in's return on its host."""
    parts = urlsplit(return_address)
    public_url = f"{parts.scheme}://{parts.netloc}"
    if parts.scheme != "https" or return_address != public_url + sign_in_return.PATH:
        return None
    return address(public_url)
