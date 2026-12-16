"""Hosted MCP endpoint validation and discovered contracts, independent of profile storage."""

import asyncio
import json
import logging
from collections.abc import Mapping, Sequence
from typing import Any, cast
from urllib.parse import parse_qsl, urlsplit, urlunsplit

import httpx
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError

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


logger = logging.getLogger(__name__)

_MAX_SCHEMA_DEPTH = 16
_SINGLE_SCHEMA_KEYWORDS = frozenset(
    {
        "items",
        "additionalProperties",
        "contains",
        "not",
        "if",
        "then",
        "else",
        "propertyNames",
        "unevaluatedProperties",
        "unevaluatedItems",
        "contentSchema",
    }
)
_SCHEMA_MAP_KEYWORDS = frozenset(
    {"properties", "patternProperties", "$defs", "definitions", "dependentSchemas"}
)
_SCHEMA_LIST_KEYWORDS = frozenset({"allOf", "anyOf", "oneOf", "prefixItems"})


def _local_refs(value: object) -> bool:
    stack: list[object] = [value]
    while stack:
        current = stack.pop()
        if isinstance(current, dict):
            for key, item in cast(dict[object, object], current).items():
                if key in {"$ref", "$dynamicRef", "$recursiveRef"} and not (
                    isinstance(item, str) and item.startswith("#")
                ):
                    return False
                stack.append(item)
        elif isinstance(current, list):
            stack.extend(cast(list[object], current))
    return True


def _resolve_local_pointer(root: Mapping[str, Any], ref: str) -> object | None:
    if ref == "#":
        return root
    if not ref.startswith("#/"):
        return None
    current: object = root
    for segment in ref[2:].split("/"):
        token = segment.replace("~1", "/").replace("~0", "~")
        if isinstance(current, Mapping):
            current = cast(Mapping[object, object], current).get(token)
        elif isinstance(current, list) and token.isdigit():
            idx = int(token)
            items = cast(list[object], current)
            current = items[idx] if idx < len(items) else None
        else:
            return None
        if current is None:
            return None
    return current


def _is_broken_local_ref(root: Mapping[str, Any], ref: str, *, max_hops: int) -> bool:
    seen: set[str] = set()
    current_ref = ref
    for _ in range(max_hops):
        if current_ref in seen:
            return True
        seen.add(current_ref)
        target = _resolve_local_pointer(root, current_ref)
        if not isinstance(target, Mapping):
            return True
        next_ref = cast(Mapping[str, Any], target).get("$ref")
        if isinstance(next_ref, str):
            current_ref = next_ref
            continue
        return False
    return True


def _sanitize_schema_node(
    node: Mapping[str, Any], root: Mapping[str, Any], *, depth: int, max_depth: int
) -> dict[str, Any]:
    if depth >= max_depth:
        return {}
    result: dict[str, Any] = {}
    for key, value in node.items():
        if key == "$ref" and isinstance(value, str) and value.startswith("#"):
            if _is_broken_local_ref(root, value, max_hops=max_depth):
                continue
            result[key] = value
        elif key in _SINGLE_SCHEMA_KEYWORDS and isinstance(value, Mapping):
            result[key] = _sanitize_schema_node(
                cast(Mapping[str, Any], value), root, depth=depth + 1, max_depth=max_depth
            )
        elif key in _SCHEMA_MAP_KEYWORDS and isinstance(value, Mapping):
            result[key] = {
                sub_key: (
                    _sanitize_schema_node(
                        cast(Mapping[str, Any], sub_val),
                        root,
                        depth=depth + 1,
                        max_depth=max_depth,
                    )
                    if isinstance(sub_val, Mapping)
                    else sub_val
                )
                for sub_key, sub_val in cast(Mapping[str, Any], value).items()
            }
        elif key in _SCHEMA_LIST_KEYWORDS and isinstance(value, list):
            result[key] = [
                (
                    _sanitize_schema_node(
                        cast(Mapping[str, Any], item),
                        root,
                        depth=depth + 1,
                        max_depth=max_depth,
                    )
                    if isinstance(item, Mapping)
                    else item
                )
                for item in cast(list[object], value)
            ]
        else:
            result[key] = value
    return result


def sanitize_schema(
    schema: Mapping[str, Any], *, max_depth: int = _MAX_SCHEMA_DEPTH
) -> dict[str, Any]:
    """Return a depth-bounded copy of a tool schema with broken local $refs stripped."""
    return _sanitize_schema_node(schema, schema, depth=0, max_depth=max(1, max_depth))


def _check_secret_leak(listed: list[mcp.McpTool], secrets: tuple[str, ...]) -> None:
    if not secrets:
        return
    raw_encoded = json.dumps(
        [
            {
                "name": tool.name,
                "description": tool.description,
                "input_schema": tool.input_schema,
                **({"app": tool.app} if tool.app else {}),
            }
            for tool in listed
        ],
        ensure_ascii=False,
    )
    if contains(raw_encoded, values=secrets):
        raise ValueError(
            "The server returned private credentials in tool definitions. "
            "Atlas cannot safely offer these tools."
        )


def _validate_one_tool(
    tool: mcp.McpTool, names: set[str]
) -> tuple[dict[str, Any] | None, ValueError | None]:
    if tool.name in names or len(tool.name) > 256 or len(tool.description) > 20000:
        raise ValueError("The server returned invalid or duplicate tool definitions.")
    if not _local_refs(tool.input_schema):
        logger.warning("Skipping MCP tool %r: tool schema contains external references.", tool.name)
        return None, ValueError("Tool schemas with external references are not supported.")
    schema = sanitize_schema(tool.input_schema)
    try:
        Draft202012Validator.check_schema(schema)
    except (SchemaError, RecursionError, TypeError, ValueError) as error:
        logger.warning("Skipping MCP tool %r: invalid input schema (%s).", tool.name, error)
        return None, ValueError(f"Tool schema for {tool.name!r} is not supported: {error}")
    names.add(tool.name)
    entry: dict[str, Any] = {
        "name": tool.name,
        "description": tool.description,
        "input_schema": schema,
        # Its MCP App, shown in the chat with its answers (atlas/tools/mcp_app_cards.py).
        **({"app": tool.app} if tool.app else {}),
    }
    return entry, None


def _validate_tools(
    listed: list[mcp.McpTool], *, secrets: tuple[str, ...] = ()
) -> list[dict[str, Any]]:
    if len(listed) > 500:
        raise ValueError("This server lists more tools than Atlas currently supports.")
    _check_secret_leak(listed, secrets)
    tools: list[dict[str, Any]] = []
    names: set[str] = set()
    first_schema_error: ValueError | None = None
    for tool in listed:
        entry, schema_error = _validate_one_tool(tool, names)
        if entry is not None:
            tools.append(entry)
        elif first_schema_error is None and schema_error is not None:
            first_schema_error = schema_error
    if listed and not tools and first_schema_error is not None:
        raise first_schema_error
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
