"""A small MCP client over Streamable HTTP, as the bearer of the rep's access token (or of the key
they pasted, for a server that takes one: SignalHire's) on a server the caller names: one tool
called, or the server's tool list read, each in a session of its own (`initialize`, then
`notifications/initialized`, then `tools/call` or `tools/list`, each a JSON-RPC 2.0 POST), with any
headers the caller names on every request (GitHub's toolsets).

A server answers a request with JSON or with a server-sent event stream; in a stream, the
message answering the request is read and anything else the server says first is skipped. The
tool list is each tool's name, description, input schema and MCP annotations (`ANNOTATIONS`),
every page of it. The annotations are only something Auto Review's reviewer reads, as Grok's does:
they never decide what a tool may do (old Atlas found paid reveals annotated read-only), which is
the caller's to decide. Refusals become `ProviderError`'s kinds, with the status and what the server
said of them, so a connection's `call` refreshes a refused token and marks a lost sign-in as it
does for every provider, and a key the server refuses is refused in its words.
"""

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, cast

import httpx

from atlas.authority import check_research
from atlas.integrations.errors import ProviderError, retry_after, said_in
from atlas.integrations.json_shapes import json_object
from atlas.integrations.mcp_stream import post

# The protocol version Atlas speaks; the server answers the one it will use.
PROTOCOL_VERSION = "2025-06-18"
_ACCEPT = "application/json, text/event-stream"
_INITIALIZE, _CALL = 1, 2
# The most pages of a tool list Atlas reads: a server that pages on past it lists too much.
_MOST_PAGES = 20
# The MCP annotations Auto Review's reviewer is given (the 2025-06-18 spec's `ToolAnnotations`):
# the title as words, each hint as true or false.
ANNOTATIONS = ("title", "readOnlyHint", "destructiveHint", "idempotentHint", "openWorldHint")


@dataclass(frozen=True)
class McpTool:
    """A tool as the server lists it: what the server says it does, and the arguments it takes."""

    name: str
    description: str
    input_schema: dict[str, Any]
    # The annotations it lists of `ANNOTATIONS`, as the server gave them; empty for none.
    annotations: dict[str, str | bool] = field(default_factory=dict[str, str | bool])
    # The MCP App it shows its answers in: the `ui://` resource its `_meta.ui.resourceUri` names
    # (or the older `_meta["ui/resourceUri"]`); "" for a tool with none.
    app: str = ""


@dataclass(frozen=True)
class _Session:
    url: str
    access_token: str
    # The server's `Mcp-Session-Id`, when it keeps sessions.
    id: str | None
    version: str
    # What every request sends besides these (GitHub's `X-MCP-Toolsets`).
    extra: Mapping[str, str]

    def headers(self) -> dict[str, str]:
        headers = {
            **self.extra,
            "Accept": _ACCEPT,
            "MCP-Protocol-Version": self.version,
        }
        if self.access_token:
            headers["Authorization"] = f"Bearer {self.access_token}"
        if self.id:
            headers["Mcp-Session-Id"] = self.id
        return headers


async def call_tool(
    http: httpx.AsyncClient,
    url: str,
    access_token: str,
    tool: str,
    arguments: dict[str, Any],
    *,
    server: str,
    strict: bool = False,
    headers: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """`tool` with `arguments` on the MCP server at `url`, `server` naming it for the rep
    ("Apollo"): what the tool answered, its structured content or its text read as JSON
    (`{"text": …}` when the text isn't a JSON object). Raises ProviderError: `token_refused`
    (HTTP 401: a refreshed token may do), `not_allowed` (403), `rate_limited` (429, with how long
    the server asked Atlas to wait), `failed` (any other refusal, a JSON-RPC error, or the tool
    saying it failed, in its words); httpx errors when the server doesn't answer. `headers` go
    with every request."""
    result = await call_tool_result(
        http, url, access_token, tool, arguments, server=server, strict=strict, headers=headers
    )
    return tool_answer(result, server)


async def call_tool_result(
    http: httpx.AsyncClient,
    url: str,
    access_token: str,
    tool: str,
    arguments: dict[str, Any],
    *,
    server: str,
    strict: bool = False,
    headers: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """`call_tool`'s call, answering the server's CallToolResult as it sent it (`content`,
    `structuredContent`, `isError`, `_meta`), for an MCP App, which reads it whole; `tool_answer`
    reads it as `call_tool` answers. Raises as `call_tool` does, but not for the tool saying it
    failed (`isError`), which stays in the result; with `strict`, a malformed result raises."""
    session = await _open(http, url, access_token, server=server, strict=strict, headers=headers)
    result = await _request(
        http, session, _CALL, "tools/call", {"name": tool, "arguments": arguments}, server=server
    )
    if strict and not _valid_tool_result(result):
        raise ProviderError("failed", f"{server} returned a malformed MCP tool result.")
    return result


async def list_tools(
    http: httpx.AsyncClient,
    url: str,
    access_token: str,
    *,
    server: str,
    strict: bool = False,
    headers: Mapping[str, str] | None = None,
) -> list[McpTool]:
    """Every tool the MCP server at `url` lists, page after page, in its order; a tool without a
    name is left out, one without an input schema takes no arguments. Raises ProviderError as
    `call_tool` does (`failed` too for a list that pages on past `_MOST_PAGES`); httpx errors when
    the server doesn't answer."""
    session = await _open(http, url, access_token, server=server, strict=strict, headers=headers)
    tools: list[McpTool] = []
    cursor: object = None
    for page in range(_MOST_PAGES):
        params: dict[str, Any] = {"cursor": cursor} if isinstance(cursor, str) else {}
        result = await _request(http, session, _CALL + page, "tools/list", params, server=server)
        if strict and not isinstance(result.get("tools"), list):
            raise ProviderError("failed", "The MCP server did not return a tools list.")
        listed = cast(list[object], result.get("tools") or [])
        if strict and not all(_valid_definition(t) for t in listed):
            raise ProviderError("failed", "The MCP server returned malformed tool definitions.")
        tools += [tool for tool in map(_tool, listed) if tool is not None]
        cursor = result.get("nextCursor")
        if not isinstance(cursor, str) or not cursor:
            return tools
    raise ProviderError("failed", f"{server} lists more tools than Atlas reads.")


def _valid_definition(value: object) -> bool:
    entry = json_object(value)
    schema = entry.get("inputSchema")
    return isinstance(entry.get("name"), str) and bool(entry["name"]) and isinstance(schema, dict)


def _tool(listed: object) -> McpTool | None:
    entry = json_object(listed)
    name = entry.get("name")
    if not isinstance(name, str) or not name:
        return None
    description = entry.get("description")
    schema = json_object(entry.get("inputSchema")) or {"type": "object", "properties": {}}
    annotated = json_object(entry.get("annotations"))
    annotations: dict[str, str | bool] = {
        key: value
        for key in ANNOTATIONS
        if isinstance(value := annotated.get(key), bool)
        or (key == "title" and isinstance(value, str))
    }
    return McpTool(
        name,
        description if isinstance(description, str) else "",
        schema,
        annotations,
        _app(json_object(entry.get("_meta"))),
    )


def _app(meta: dict[str, Any]) -> str:
    """The `ui://` resource a tool's `_meta` names for its MCP App, or ""."""
    uri = json_object(meta.get("ui")).get("resourceUri") or meta.get("ui/resourceUri")
    return uri if isinstance(uri, str) and uri.startswith("ui://") and len(uri) <= 2048 else ""


async def read_resource(
    http: httpx.AsyncClient,
    url: str,
    access_token: str,
    uri: str,
    *,
    server: str,
    headers: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """The resource `uri` the MCP server at `url` serves (`resources/read`): its content entry as
    the server gave it (`mimeType`, `text` or `blob`, `_meta`). Raises ProviderError as
    `call_tool` does, `failed` too when the answer holds no content for `uri`; httpx errors when
    the server doesn't answer."""
    session = await _open(http, url, access_token, server=server, headers=headers)
    result = await _request(http, session, _CALL, "resources/read", {"uri": uri}, server=server)
    contents = result.get("contents")
    found = next(
        (
            json_object(each)
            for each in (cast(list[object], contents) if isinstance(contents, list) else [])
            if json_object(each).get("uri") == uri
        ),
        None,
    )
    if found is None:
        raise ProviderError("failed", f"{server} didn't send its app.")
    return found


async def _open(
    http: httpx.AsyncClient,
    url: str,
    access_token: str,
    *,
    server: str,
    strict: bool = False,
    headers: Mapping[str, str] | None = None,
) -> _Session:
    """A session on the server, initialized and told so."""
    session = await _initialize(
        http, url, access_token, server=server, strict=strict, headers=headers or {}
    )
    check_research()
    answered = await post(
        http, url, {"jsonrpc": "2.0", "method": "notifications/initialized"}, session.headers()
    )
    _raise_for_status(answered, server)
    return session


async def _initialize(
    http: httpx.AsyncClient,
    url: str,
    access_token: str,
    *,
    server: str,
    strict: bool,
    headers: Mapping[str, str],
) -> _Session:
    params = {
        "protocolVersion": PROTOCOL_VERSION,
        "capabilities": {},
        "clientInfo": {"name": "Atlas", "version": "1"},
    }
    opening = _Session(url, access_token, None, PROTOCOL_VERSION, headers)
    check_research()
    response = await post(
        http,
        url,
        {"jsonrpc": "2.0", "id": _INITIALIZE, "method": "initialize", "params": params},
        opening.headers(),
    )
    result = _result(response, _INITIALIZE, server)
    version = result.get("protocolVersion")
    if strict and (
        version not in {"2025-03-26", PROTOCOL_VERSION}
        or not isinstance(result.get("capabilities"), dict)
    ):
        raise ProviderError(
            "failed",
            "This server does not support Atlas's Streamable HTTP MCP "
            "protocol. Legacy HTTP+SSE and other transports are unsupported.",
        )
    return _Session(
        url,
        access_token,
        response.headers.get("mcp-session-id"),
        version if isinstance(version, str) else PROTOCOL_VERSION,
        headers,
    )


async def _request(
    http: httpx.AsyncClient,
    session: _Session,
    request_id: int,
    method: str,
    params: dict[str, Any],
    *,
    server: str,
) -> dict[str, Any]:
    check_research()
    response = await post(
        http,
        session.url,
        {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params},
        session.headers(),
    )
    return _result(response, request_id, server)


def _result(response: httpx.Response, request_id: int, server: str) -> dict[str, Any]:
    """The result of the JSON-RPC request `request_id` in the server's answer, JSON or a stream.
    Raises ProviderError."""
    _raise_for_status(response, server)
    message = _answering(response, request_id)
    if message is None:
        raise ProviderError("failed", f"{server} didn't answer Atlas's request.")
    error = json_object(message.get("error"))
    if error:
        raise ProviderError("failed", f"{server} refused: {error.get('message') or error}.")
    return json_object(message.get("result"))


def _answering(response: httpx.Response, request_id: int) -> dict[str, Any] | None:
    """The message answering `request_id`: the body, or the event in a stream that carries it."""
    if response.headers.get("content-type", "").startswith("text/event-stream"):
        messages = [_parsed(data) for data in _event_data(response.text)]
    else:
        messages = [_parsed(response.text)]
    return next(
        (
            message
            for message in messages
            if message.get("id") == request_id and ("result" in message or "error" in message)
        ),
        None,
    )


def _event_data(stream: str) -> list[str]:
    """Each event's data in a server-sent event stream, its `data:` lines joined."""
    events: list[str] = []
    for block in stream.replace("\r\n", "\n").split("\n\n"):
        data = [
            line.removeprefix("data:").removeprefix(" ")
            for line in block.split("\n")
            if line.startswith("data:")
        ]
        if data:
            events.append("\n".join(data))
    return events


def _parsed(text: str) -> dict[str, Any]:
    try:
        return json_object(json.loads(text))
    except (ValueError, RecursionError):
        return {}


def _raise_for_status(response: httpx.Response, server: str) -> None:
    status, said = response.status_code, said_in(response)
    if status == 401:
        raise ProviderError(
            "token_refused", f"{server} no longer accepts Atlas's sign-in.", status=401, said=said
        )
    if status == 403:
        raise ProviderError(
            "not_allowed", f"{server} doesn't allow Atlas that.", status=403, said=said
        )
    if status == 429:
        raise ProviderError(
            "rate_limited",
            f"{server} says Atlas is asking too often.",
            retry_after=retry_after(response),
            status=429,
            said=said,
        )
    if response.is_error:
        raise ProviderError(
            "failed", f"{server} answered with an error ({status}).", status=status, said=said
        )


def _valid_tool_result(result: dict[str, Any]) -> bool:
    content = result.get("content", [])
    if not isinstance(content, list):
        return False
    if "content" not in result and not isinstance(result.get("structuredContent"), dict):
        return False
    if "structuredContent" in result and not isinstance(result["structuredContent"], dict):
        return False
    if "isError" in result and not isinstance(result["isError"], bool):
        return False
    for block in cast(list[object], content):
        entry = json_object(block)
        if not isinstance(entry.get("type"), str):
            return False
        if entry["type"] == "text" and not isinstance(entry.get("text"), str):
            return False
    return True


def tool_answer(result: dict[str, Any], server: str) -> dict[str, Any]:
    """A CallToolResult, as `call_tool_result` checked it, as `call_tool` answers it. Raises
    ProviderError `failed` for the tool saying it failed."""
    blocks = [json_object(block) for block in cast(list[object], result.get("content") or [])]
    text = "\n".join(str(b.get("text", "")) for b in blocks if b.get("type") == "text")
    if result.get("isError") is True:
        raise ProviderError("failed", f"{server} said: {text or 'the tool failed.'}")
    unsupported = [str(b.get("type", "unknown")) for b in blocks if b.get("type") != "text"]
    structured = result.get("structuredContent")
    decoded: object = None
    if not isinstance(structured, dict):
        try:
            decoded = json.loads(text)
        except (ValueError, RecursionError):
            decoded = None
    answer: dict[str, Any] = (
        cast(dict[str, Any], structured)
        if isinstance(structured, dict)
        else (cast(dict[str, Any], decoded) if isinstance(decoded, dict) else {"text": text})
    )
    if unsupported:
        answer["unsupported_content"] = unsupported
    return answer
