"""The pretend Graph's /me profile: immutable identity, primary address, name and aliases."""

import httpx


def answer(address: str, name: str, aliases: list[str]) -> httpx.Response:
    """The same account profile for sign-in and instant subscription identity checks."""
    return httpx.Response(
        200,
        json={
            "id": "user-" + address,
            "mail": address,
            "userPrincipalName": address,
            "displayName": name,
            "proxyAddresses": aliases,
        },
    )
