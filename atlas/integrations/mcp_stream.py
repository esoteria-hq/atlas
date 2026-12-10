"""Bounded MCP HTTP responses, ending SSE reads when the requested JSON-RPC answer arrives."""

import asyncio
import json
from typing import Any, cast

import httpx

from atlas.authority import check_research

_LIMIT = 2 * 1024 * 1024


def _copy(
    response: httpx.Response, content: bytes, *, json_content: bool = False
) -> httpx.Response:
    headers = {
        k: v
        for k, v in response.headers.items()
        if k not in {"content-encoding", "content-length", "transfer-encoding"}
    }
    if json_content:
        headers["content-type"] = "application/json"
    return httpx.Response(
        response.status_code, headers=headers, content=content, request=response.request
    )


def _answer(event: bytes, request_id: object) -> bytes | None:
    data = b"\n".join(
        line[5:].lstrip(b" ") for line in event.split(b"\n") if line.startswith(b"data:")
    )
    try:
        value: object = json.loads(data)
    except (ValueError, UnicodeError, RecursionError):
        return None
    if isinstance(value, dict):
        message = cast(dict[str, Any], value)
        if message.get("id") == request_id and ("result" in message or "error" in message):
            return data
    return None


async def post(
    http: httpx.AsyncClient, url: str, body: dict[str, Any], headers: dict[str, str]
) -> httpx.Response:
    """Read at most 2 MiB and 20 seconds; never wait for SSE EOF after the matching answer."""
    payload = json.dumps(body, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode(
        "utf-8"
    )
    request_headers = (
        headers
        if any(k.lower() == "content-type" for k in headers)
        else {**headers, "Content-Type": "application/json"}
    )
    try:
        async with (
            asyncio.timeout(20),
            http.stream("POST", url, content=payload, headers=request_headers) as response,
        ):
            if response.is_redirect:
                raise httpx.RemoteProtocolError(
                    "Use the direct Streamable HTTP MCP URL; redirects are unsupported."
                )
            if "id" not in body and response.status_code < 400:
                return _copy(response, b"")
            sse = response.headers.get("content-type", "").startswith("text/event-stream")
            buffer = b""
            size = 0
            async for chunk in response.aiter_bytes():
                check_research()
                size += len(chunk)
                if size > _LIMIT:
                    raise httpx.ReadError("The MCP response exceeds Atlas's size limit.")
                buffer += chunk
                if sse and response.status_code < 400:
                    buffer = buffer.replace(b"\r\n", b"\n")
                    while b"\n\n" in buffer:
                        event, buffer = buffer.split(b"\n\n", 1)
                        answer = _answer(event, body.get("id"))
                        if answer is not None:
                            return _copy(response, answer, json_content=True)
            return _copy(response, buffer)
    except TimeoutError as error:
        raise httpx.ReadTimeout("The MCP server did not answer within its time limit.") from error
