"""Hosted MCP endpoint validation and discovered contracts, independent of profile storage."""

import asyncio
import json
from collections.abc import Mapping, Sequence
from typing import Any, cast
from urllib.parse import parse_qsl, urlsplit, urlunsplit

import httpx
from jsonschema import Draft202012Validator

from atlas.apps import APPS, McpRoute
from atlas.config import capabilities, finance_switched_on
from atlas.credential_values import contains
from atlas.hosted_mcp_catalog import require_url
from atlas.integrations import mcp, mcp_stdio
from atlas.integrations.finance_apps import FINANCE_APPS
from atlas.integrations.finance_mcp import FinanceMcp
from atlas.integrations.mcp_sign_in import McpServer
from atlas.integrations.public_address import address_refusal, local_or_public_address_refusal
from atlas.web_origins import ascii_host


def endpoint(url: str) -> str:
    """An allowed MCP endpoint, preserving noncredential queries and refusing known restrictions.
    Self-hosted Atlas allows localhost and LAN HTTP/HTTPS servers while still blocking link-local
    metadata addresses; hosted Atlas requires a public HTTPS endpoint."""
    parts = urlsplit(url.strip())
    plain = urlunsplit(parts._replace(query=""))
    allow_loopback = capabilities().allow_loopback_endpoints
    if allow_loopback:
        if local_or_public_address_refusal(plain) or parts.fragment:
            raise ValueError("Use an HTTP or HTTPS server URL without credentials or fragments.")
    elif address_refusal(plain) or parts.fragment:
        raise ValueError("Use a public HTTPS server URL without credentials or fragments.")
    if any(
        k.casefold().replace("-", "_")
        in {
            "token",
            "key",
            "api_key",
            "apikey",
            "api_token",
            "password",
            "secret",
            "access_token",
            "refresh_token",
            "id_token",
            "client_secret",
            "secret_key",
            "authorization",
            "auth",
            "bearer",
            "signature",
            "sig",
        }
        for k, _ in parse_qsl(parts.query)
    ):
        raise ValueError("Supply credentials in the protected authentication field, not the URL.")
    host = ascii_host(parts.hostname or "").rstrip(".").casefold()
    for finance in FINANCE_APPS.values():
        if not isinstance(finance, FinanceMcp):
            continue
        if (
            not finance_switched_on(finance.server.provider)
            and urlsplit(finance.server.resource).hostname == host
        ):
            raise ValueError(
                f"Atlas cannot connect {finance.name} while its connector is switched off."
            )
    for app in APPS:
        if app.switched_off and isinstance(app.route, McpRoute):
            known = urlsplit(app.route.address)
            if known.hostname and known.hostname == host:
                raise ValueError(
                    f"Atlas cannot connect {app.name} while its connector is switched off."
                )
    scheme = parts.scheme.lower() if allow_loopback and parts.scheme.lower() == "http" else "https"
    return urlunsplit(parts._replace(scheme=scheme, netloc=parts.netloc.lower()))


def _local_refs(value: object) -> bool:
    if isinstance(value, dict):
        return all(
            (
                key not in {"$ref", "$dynamicRef", "$recursiveRef"}
                or isinstance(item, str)
                and item.startswith("#")
            )
            and _local_refs(item)
            for key, item in cast(dict[str, object], value).items()
        )
    if isinstance(value, list):
        return all(_local_refs(item) for item in cast(list[object], value))
    return True


def _validate_tools(
    listed: list[mcp.McpTool], *, secrets: tuple[str, ...] = ()
) -> list[dict[str, Any]]:
    if len(listed) > 500:
        raise ValueError("This server lists more tools than Atlas currently supports.")
    tools: list[dict[str, Any]] = []
    names: set[str] = set()
    for tool in listed:
        if tool.name in names or len(tool.name) > 256 or len(tool.description) > 20000:
            raise ValueError("The server returned invalid or duplicate tool definitions.")
        if not _local_refs(tool.input_schema):
            raise ValueError("Tool schemas with external references are not supported.")
        Draft202012Validator.check_schema(tool.input_schema)
        names.add(tool.name)
        tools.append(
            {
                "name": tool.name,
                "description": tool.description,
                "input_schema": tool.input_schema,
                # Its MCP App, shown in the chat with its answers (atlas/tools/mcp_app_cards.py).
                **({"app": tool.app} if tool.app else {}),
            }
        )
    encoded = json.dumps(tools, ensure_ascii=False)
    if len(encoded.encode()) > 1024 * 1024:
        raise ValueError("The server's tool definitions exceed Atlas's size limit.")
    if secrets and contains(encoded, values=secrets):
        raise ValueError(
            "The server returned private credentials in tool definitions. "
            "Atlas cannot safely offer these tools."
        )
    return tools


async def discover(http: httpx.AsyncClient, url: str, token: str) -> list[dict[str, Any]]:
    """Initialize and list bounded, valid contracts, never execute a business tool."""
    endpoint(url)
    require_url(url)
    try:
        async with asyncio.timeout(20):
            listed = await mcp.list_tools(http, url, token, server="Custom MCP", strict=True)
    except TimeoutError as error:
        raise httpx.ReadTimeout("The MCP tool list exceeded its time limit.") from error
    return _validate_tools(listed, secrets=(token,) if token else ())


async def discover_stdio(
    command: str, args: Sequence[str], env: Mapping[str, str]
) -> list[dict[str, Any]]:
    """Initialize a local stdio MCP process and list bounded, valid contracts."""
    listed = await mcp_stdio.list_tools(command, args, env, server="Custom MCP", strict=True)
    return _validate_tools(listed, secrets=tuple(v for v in env.values() if v))


def server(url: str, registration: str, metadata: str | None = None) -> McpServer:
    """A slot/attempt-specific OAuth client; automatic refresh is optional, never assumed."""
    parts = urlsplit(url)
    return McpServer(
        provider="custom_mcp",
        name="Custom MCP",
        resource=url,
        issuer=f"{parts.scheme or 'https'}://{parts.netloc}",
        scopes=(),
        at=registration,
        refresh_optional=True,
        resource_metadata_url=metadata,
    )
