"""Host-side default-deny HTTP egress and zero-secret credential proxy for terminal commands.

Runs outside the bubblewrap sandbox on loopback (`127.0.0.1`). Commands receive only opaque
placeholder tokens and the proxy URL; raw secrets stay in host memory and are injected only when
a request matches the credential's exact host, port, path prefix, and placeholder token.
"""

from __future__ import annotations

import asyncio
import contextlib
import ipaddress
import re
import secrets
import socket
import ssl
from collections.abc import Sequence
from dataclasses import dataclass
from urllib.parse import urlsplit

from cloud_computer import command_secrets
from cloud_computer.async_cleanup import finish_cleanup
from cloud_computer.egress_policy import (
    DEFAULT_ALLOWED_HOSTS as DEFAULT_ALLOWED_HOSTS,
)
from cloud_computer.egress_policy import (
    DEFAULT_ALLOWED_PORTS as DEFAULT_ALLOWED_PORTS,
)
from cloud_computer.egress_policy import (
    HEADER_NAME_PATTERN,
    HOP_HEADERS,
    normalize_target_host,
)
from cloud_computer.egress_policy import (
    PROXY_TOKEN_HEADER as PROXY_TOKEN_HEADER,
)
from cloud_computer.egress_policy import (
    EgressPolicy as EgressPolicy,
)
from cloud_computer.egress_policy import (
    ProxyCredential as ProxyCredential,
)
from cloud_computer.egress_policy import (
    default_allowed_hosts as default_allowed_hosts,
)
from cloud_computer.egress_policy import (
    load_package_sources as load_package_sources,
)
from cloud_computer.egress_policy import (
    normalize_host_pattern as normalize_host_pattern,
)

PLACEHOLDER_PREFIX = "atlas_proxy_"
CREDENTIAL_PROXY_ENV = "ATLAS_CREDENTIAL_PROXY"
CREDENTIAL_NAMES_ENV = "ATLAS_PROXY_CREDENTIAL_NAMES"
BLOCKED_HEADER = "X-Atlas-Egress-Blocked"

_CHUNK = 64 * 1024
_HEAD_LIMIT = 64 * 1024
_HEAD_SECONDS = 10.0
_OPEN_SECONDS = 15.0
_CLOSE_SECONDS = 5.0
_REQUEST_HOST = re.compile(r"^[A-Za-z0-9._:-]{1,253}$")
_TUNNELLED = b"HTTP/1.1 200 Connection Established\r\n\r\n"


class EgressBlocked(Exception):
    """A request was refused by the egress policy or credential scope check."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True, slots=True)
class _ParsedHead:
    method: str
    target: str
    version: str
    headers: tuple[tuple[str, str], ...]


@dataclass(frozen=True, slots=True)
class _StreamPair:
    reader: asyncio.StreamReader
    writer: asyncio.StreamWriter


class EgressProxy:
    """Loopback-only HTTP proxy enforcing `EgressPolicy` and host-side credential forwarding."""

    def __init__(
        self,
        policy: EgressPolicy | None = None,
        credentials: Sequence[ProxyCredential] = (),
        *,
        host: str = "127.0.0.1",
        port: int = 0,
    ) -> None:
        try:
            is_loopback = ipaddress.ip_address(host).is_loopback
        except ValueError:
            is_loopback = host.lower() == "localhost"
        if not is_loopback:
            raise ValueError(f"EgressProxy must bind to loopback only, got {host!r}.")
        self.policy = policy or EgressPolicy()
        self._bind_host = host
        self._bind_port = port
        self._server: asyncio.Server | None = None
        self._connections: set[asyncio.Task[None]] = set()
        self._by_name: dict[str, tuple[str, ProxyCredential]] = {}
        self._by_placeholder: dict[str, ProxyCredential] = {}
        for cred in credentials:
            if cred.name in self._by_name:
                raise ValueError(f"Duplicate proxy credential name: {cred.name}")
            placeholder = f"{PLACEHOLDER_PREFIX}{secrets.token_urlsafe(24)}"
            self._by_name[cred.name] = (placeholder, cred)
            self._by_placeholder[placeholder] = cred
        self._secret_values: tuple[str, ...] = tuple(cred.secret_value for cred in credentials)

    @property
    def port(self) -> int:
        if self._server is None or not self._server.sockets:
            raise RuntimeError("The egress proxy hasn't started.")
        return int(self._server.sockets[0].getsockname()[1])

    @property
    def proxy_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    @property
    def credential_proxy_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/cred"

    @property
    def secret_values(self) -> tuple[str, ...]:
        return self._secret_values

    def placeholder_for(self, name: str) -> str:
        return self._by_name[name][0]

    def sandbox_environment(self) -> dict[str, str]:
        """Environment variables for the sandboxed command: proxy URLs and opaque placeholders."""
        env: dict[str, str] = {
            "HTTP_PROXY": self.proxy_url,
            "HTTPS_PROXY": self.proxy_url,
            "http_proxy": self.proxy_url,
            "https_proxy": self.proxy_url,
            "NO_PROXY": "",
            "no_proxy": "",
        }
        if self._by_name:
            env[CREDENTIAL_PROXY_ENV] = self.credential_proxy_url
            env[CREDENTIAL_NAMES_ENV] = ",".join(sorted(self._by_name))
            for name, (placeholder, _cred) in self._by_name.items():
                env[name] = placeholder
        return env

    async def start(self) -> None:
        if self._server is not None:
            return
        self._server = await asyncio.start_server(
            self._serve, self._bind_host, self._bind_port, limit=_HEAD_LIMIT
        )

    async def close(self) -> None:
        server, self._server = self._server, None
        if server is None:
            return

        async def _teardown() -> None:
            server.close()
            open_now = list(self._connections)
            for task in open_now:
                task.cancel()
            if open_now:
                await asyncio.wait(open_now)
            await server.wait_closed()

        await finish_cleanup(_teardown())

    async def __aenter__(self) -> EgressProxy:
        await self.start()
        return self

    async def __aexit__(self, *_exc: object) -> None:
        await self.close()

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        current = asyncio.current_task()
        assert current is not None
        self._connections.add(current)
        upstream_writer: asyncio.StreamWriter | None = None
        try:
            head = await _read_head(reader)
            if head is None:
                return
            parsed = _parse_head(head)
            if parsed is None:
                await _write_response(writer, 400, "Bad Request", "Malformed HTTP request\n")
                return
            if parsed.method == "CONNECT":
                upstream_writer = await self._handle_connect(parsed, reader, writer)
                return
            cred_route = self._match_cred_route(parsed.target)
            if cred_route is not None:
                cred_name, upstream_path = cred_route
                upstream_writer = await self._handle_credential_forward(
                    parsed, cred_name, upstream_path, reader, writer
                )
                return
            upstream_writer = await self._handle_http_proxy(parsed, reader, writer)
        except EgressBlocked as blocked:
            body = self._scrub(f"Egress blocked ({blocked.code}): {blocked.message}\n")
            await _write_response(
                writer, 403, "Forbidden", body, extra_headers=[(BLOCKED_HEADER, blocked.code)]
            )
        except OSError as error:
            body = self._scrub(f"Upstream connection failed: {type(error).__name__}\n")
            await _write_response(writer, 502, "Bad Gateway", body)
        finally:
            self._connections.discard(current)
            if upstream_writer is not None:
                await _closed(upstream_writer)
            await _closed(writer)

    async def _handle_connect(
        self,
        parsed: _ParsedHead,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> asyncio.StreamWriter | None:
        host, port = _parse_connect_target(parsed.target)
        if host is None or port is None:
            await _write_response(writer, 400, "Bad Request", "Invalid CONNECT authority\n")
            return None
        self._check_egress_allowed(host, port)
        addresses = await self._resolve_allowed(host, port)
        up_reader, up_writer = await _open_addresses(addresses, port)
        writer.write(_TUNNELLED)
        await writer.drain()
        await _relay_tunnel(reader, writer, up_reader, up_writer)
        return up_writer

    async def _handle_credential_forward(
        self,
        parsed: _ParsedHead,
        cred_name: str,
        upstream_path: str,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> asyncio.StreamWriter:
        entry = self._by_name.get(cred_name)
        if entry is None:
            raise EgressBlocked("unknown-credential", f"Unknown credential route {cred_name!r}.")
        expected_placeholder, cred = entry
        self._reject_foreign_placeholders(parsed, allowed_placeholder=expected_placeholder)
        presented = _extract_presented_token(parsed.headers, cred)
        if presented is None or not secrets.compare_digest(presented, expected_placeholder):
            raise EgressBlocked(
                "invalid-credential-token", "Missing or invalid proxy credential token."
            )
        if not cred.matches_path(upstream_path):
            raise EgressBlocked(
                "credential-path-denied", "Request path is outside the credential path prefix."
            )
        addresses = await self._resolve_allowed(cred.normalized_host, cred.effective_port)
        headers = _build_credential_headers(parsed.headers, cred)
        head_bytes = _serialize_head(parsed.method, upstream_path, parsed.version, headers)
        ssl_ctx = ssl.create_default_context() if cred.scheme == "https" else None
        up_reader, up_writer = await _open_addresses(
            addresses,
            cred.effective_port,
            ssl_ctx=ssl_ctx,
            server_hostname=cred.normalized_host if ssl_ctx else None,
        )
        await _relay_http(
            _StreamPair(reader, writer),
            _StreamPair(up_reader, up_writer),
            head_bytes,
            parsed.headers,
        )
        return up_writer

    async def _handle_http_proxy(
        self,
        parsed: _ParsedHead,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> asyncio.StreamWriter:
        if any(placeholder in parsed.target for placeholder in self._by_placeholder):
            raise EgressBlocked(
                "credential-in-url", "Proxy credential placeholders are not allowed in URLs."
            )
        try:
            parts = urlsplit(parsed.target)
            host = parts.hostname
            port = parts.port or (443 if parts.scheme == "https" else 80)
        except ValueError as error:
            raise EgressBlocked("malformed", "Malformed proxy URL.") from error
        if parts.scheme != "http" or not host or not _REQUEST_HOST.fullmatch(host):
            raise EgressBlocked("unsupported-scheme", "Only HTTP proxy targets are supported.")
        path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        self._check_egress_allowed(host, port)
        forwarded_headers = self._substitute_or_reject_placeholders(
            parsed.headers, normalize_target_host(host), port, path
        )
        addresses = await self._resolve_allowed(host, port)
        head_bytes = _serialize_head(parsed.method, path, parsed.version, forwarded_headers)
        up_reader, up_writer = await _open_addresses(addresses, port)
        await _relay_http(
            _StreamPair(reader, writer),
            _StreamPair(up_reader, up_writer),
            head_bytes,
            parsed.headers,
        )
        return up_writer

    def _match_cred_route(self, target: str) -> tuple[str, str] | None:
        raw_path: str | None = None
        if target.startswith("/cred/"):
            raw_path = target
        elif target.startswith("http://"):
            with contextlib.suppress(ValueError):
                parts = urlsplit(target)
                host = parts.hostname or ""
                port = parts.port or 80
                if host in ("127.0.0.1", "localhost") and port == self.port:
                    candidate = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
                    if candidate.startswith("/cred/"):
                        raw_path = candidate
        if raw_path is None:
            return None
        remainder = raw_path.removeprefix("/cred/")
        name, sep, rest = remainder.partition("/")
        if not name:
            return None
        if not sep:
            name_only, qsep, query = name.partition("?")
            return name_only, (f"/?{query}" if qsep else "/")
        return name, f"/{rest}"

    def _check_egress_allowed(self, host: str, port: int) -> None:
        if not self.policy.allows_host(host):
            raise EgressBlocked("host-not-allowed", f"Host {host!r} is not in egress allowlist.")
        if not self.policy.allows_port(port):
            raise EgressBlocked("port-not-allowed", f"Port {port} is not in allowed egress ports.")

    async def _resolve_allowed(self, host: str, port: int) -> list[str]:
        normalized = normalize_target_host(host)
        if (
            (normalized == "localhost" or normalized.endswith(".localhost"))
            and self.policy.block_private_ips
            and not self.policy.allow_loopback_upstream
        ):
            raise EgressBlocked("private-address", f"Host {host!r} resolves to loopback.")
        try:
            literal = ipaddress.ip_address(normalized)
        except ValueError:
            literal = None
        if literal is not None:
            if not self.policy.allows_address(literal):
                raise EgressBlocked("private-address", f"Address {host!r} is private or blocked.")
            return [str(literal)]
        async with asyncio.timeout(_OPEN_SECONDS):
            answers = await asyncio.get_running_loop().getaddrinfo(
                normalized, port, type=socket.SOCK_STREAM
            )
        addresses = list(dict.fromkeys(str(answer[4][0]) for answer in answers))
        if not addresses:
            raise EgressBlocked("private-address", f"Host {host!r} resolved to no addresses.")
        for addr_text in addresses:
            try:
                parsed_ip = ipaddress.ip_address(addr_text)
            except ValueError as error:
                raise EgressBlocked("private-address", "Unrecognized resolved IP.") from error
            if not self.policy.allows_address(parsed_ip):
                raise EgressBlocked(
                    "private-address",
                    f"Host {host!r} resolves to a private or restricted IP address.",
                )
        return addresses

    def _reject_foreign_placeholders(
        self, parsed: _ParsedHead, *, allowed_placeholder: str
    ) -> None:
        for placeholder in self._by_placeholder:
            if placeholder == allowed_placeholder:
                continue
            if placeholder in parsed.target or any(
                placeholder in value for _, value in parsed.headers
            ):
                raise EgressBlocked(
                    "credential-scope-mismatch",
                    "A different credential placeholder cannot be sent on this route.",
                )

    def _substitute_or_reject_placeholders(
        self, headers: tuple[tuple[str, str], ...], host: str, port: int, path: str
    ) -> list[tuple[str, str]]:
        hop_extra = _connection_tokens(headers)
        matched_creds: list[ProxyCredential] = []
        for name, value in headers:
            for placeholder, cred in self._by_placeholder.items():
                if placeholder not in value:
                    continue
                if cred.normalized_host != host or cred.effective_port != port:
                    raise EgressBlocked(
                        "credential-host-mismatch",
                        f"Credential {cred.name} is not authorized for {host}:{port}.",
                    )
                if not cred.matches_path(path):
                    raise EgressBlocked(
                        "credential-path-denied",
                        f"Credential {cred.name} is not authorized for path {path!r}.",
                    )
                if name.lower() not in (cred.header_name.lower(), PROXY_TOKEN_HEADER.lower()):
                    raise EgressBlocked(
                        "credential-header-mismatch",
                        f"Credential {cred.name} cannot be sent in header {name!r}.",
                    )
                if cred not in matched_creds:
                    matched_creds.append(cred)
        drop_names = HOP_HEADERS | hop_extra | {PROXY_TOKEN_HEADER.lower()}
        drop_names |= {cred.header_name.lower() for cred in matched_creds}
        kept = [(k, v) for k, v in headers if k.lower() not in drop_names]
        kept.extend(
            (cred.header_name, f"{cred.header_prefix}{cred.secret_value}") for cred in matched_creds
        )
        kept.append(("Connection", "close"))
        return kept

    def _scrub(self, text: str) -> str:
        return command_secrets.hidden(text, self._secret_values)


def command_egress_proxy(
    *,
    egress_policy: EgressPolicy | None = None,
    egress_allowlist: Sequence[str] | None = None,
    proxy_credentials: Sequence[ProxyCredential] | None = None,
) -> EgressProxy | None:
    """Create a per-command `EgressProxy` when egress policy or proxy credentials are requested."""
    creds = tuple(proxy_credentials or ())
    if egress_policy is None and egress_allowlist is None and not creds:
        return None
    if egress_policy is not None:
        policy = egress_policy
    elif egress_allowlist is not None:
        policy = EgressPolicy(allowed_hosts=frozenset(egress_allowlist))
    else:
        cred_hosts = frozenset(cred.normalized_host for cred in creds)
        cred_ports = frozenset(cred.effective_port for cred in creds)
        policy = EgressPolicy(
            allowed_hosts=DEFAULT_ALLOWED_HOSTS | cred_hosts,
            allowed_ports=DEFAULT_ALLOWED_PORTS | cred_ports,
        )
    return EgressProxy(policy=policy, credentials=creds)


async def _read_head(reader: asyncio.StreamReader) -> bytes | None:
    try:
        async with asyncio.timeout(_HEAD_SECONDS):
            return await reader.readuntil(b"\r\n\r\n")
    except (TimeoutError, OSError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
        return None


def _parse_request_line(line: bytes) -> tuple[str, str, str] | None:
    parts = line.split(b" ")
    if len(parts) != 3 or not parts[2].startswith(b"HTTP/1."):
        return None
    try:
        method, target, version = (part.decode("ascii") for part in parts)
    except UnicodeDecodeError:
        return None
    if not method or not target:
        return None
    return method, target, version


def _parse_headers(raw_lines: Sequence[bytes]) -> tuple[tuple[str, str], ...] | None:
    headers: list[tuple[str, str]] = []
    for raw_line in raw_lines:
        if b":" not in raw_line:
            return None
        raw_name, raw_value = raw_line.split(b":", 1)
        try:
            name = raw_name.decode("ascii").strip()
            value = raw_value.decode("latin-1").strip()
        except UnicodeDecodeError:
            return None
        if not name or not HEADER_NAME_PATTERN.fullmatch(name):
            return None
        headers.append((name, value))
    return tuple(headers)


def _parse_head(head: bytes) -> _ParsedHead | None:
    lines = head.removesuffix(b"\r\n\r\n").split(b"\r\n")
    if not lines:
        return None
    request_line = _parse_request_line(lines[0])
    if request_line is None:
        return None
    headers = _parse_headers(lines[1:])
    if headers is None or not _valid_framing_headers(headers):
        return None
    method, target, version = request_line
    return _ParsedHead(method=method, target=target, version=version, headers=headers)


def _valid_framing_headers(headers: Sequence[tuple[str, str]]) -> bool:
    cl_values = [v for k, v in headers if k.lower() == "content-length"]
    has_te = any(k.lower() == "transfer-encoding" for k, _ in headers)
    if len(cl_values) > 1 or (cl_values and has_te):
        return False
    return not (cl_values and not cl_values[0].isdigit())


def _parse_connect_target(target: str) -> tuple[str | None, int | None]:
    try:
        parsed = urlsplit(f"//{target}")
    except ValueError:
        return None, None
    host, port = parsed.hostname, parsed.port
    if not host or port is None or not _REQUEST_HOST.fullmatch(host):
        return None, None
    return host, port


def _extract_presented_token(
    headers: tuple[tuple[str, str], ...], cred: ProxyCredential
) -> str | None:
    for name, value in headers:
        if name.lower() == PROXY_TOKEN_HEADER.lower():
            return value.strip()
    for name, value in headers:
        if name.lower() == cred.header_name.lower():
            if cred.header_prefix and value.startswith(cred.header_prefix):
                return value.removeprefix(cred.header_prefix).strip()
            return value.strip()
    return None


def _connection_tokens(headers: tuple[tuple[str, str], ...]) -> set[str]:
    tokens: set[str] = set()
    for name, value in headers:
        if name.lower() == "connection":
            for part in value.split(","):
                if token := part.strip().lower():
                    tokens.add(token)
    return tokens


def _build_credential_headers(
    headers: tuple[tuple[str, str], ...], cred: ProxyCredential
) -> list[tuple[str, str]]:
    drop = (
        HOP_HEADERS
        | _connection_tokens(headers)
        | {"host", PROXY_TOKEN_HEADER.lower(), cred.header_name.lower()}
    )
    kept = [(k, v) for k, v in headers if k.lower() not in drop]
    kept.insert(0, ("Host", cred.host_header()))
    kept.append((cred.header_name, f"{cred.header_prefix}{cred.secret_value}"))
    kept.append(("Connection", "close"))
    return kept


def _serialize_head(
    method: str, path: str, version: str, headers: Sequence[tuple[str, str]]
) -> bytes:
    lines = [f"{method} {path} {version}", *(f"{name}: {value}" for name, value in headers)]
    return ("\r\n".join(lines) + "\r\n\r\n").encode("latin-1")


async def _open_addresses(
    addresses: list[str],
    port: int,
    *,
    ssl_ctx: ssl.SSLContext | None = None,
    server_hostname: str | None = None,
) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
    last_error: OSError = OSError("Unable to connect to upstream host.")
    for address in addresses:
        try:
            async with asyncio.timeout(_OPEN_SECONDS):
                return await asyncio.open_connection(
                    address, port, ssl=ssl_ctx, server_hostname=server_hostname, limit=_CHUNK
                )
        except OSError as error:
            last_error = error
    raise last_error


async def _relay_tunnel(
    client_reader: asyncio.StreamReader,
    client_writer: asyncio.StreamWriter,
    up_reader: asyncio.StreamReader,
    up_writer: asyncio.StreamWriter,
) -> None:
    async def pump(src: asyncio.StreamReader, dst: asyncio.StreamWriter) -> None:
        while data := await src.read(_CHUNK):
            dst.write(data)
            await dst.drain()
        if dst.can_write_eof():
            with contextlib.suppress(OSError):
                dst.write_eof()

    try:
        async with asyncio.TaskGroup() as group:
            group.create_task(pump(client_reader, up_writer))
            group.create_task(pump(up_reader, client_writer))
    except* OSError:
        pass


async def _forward_http_request(
    client_reader: asyncio.StreamReader,
    up_writer: asyncio.StreamWriter,
    head_bytes: bytes,
    request_headers: tuple[tuple[str, str], ...],
) -> None:
    content_length = _content_length(request_headers)
    is_chunked = any(
        k.lower() == "transfer-encoding" and "chunked" in v.lower() for k, v in request_headers
    )
    up_writer.write(head_bytes)
    await up_writer.drain()
    if is_chunked:
        while data := await client_reader.read(_CHUNK):
            up_writer.write(data)
            await up_writer.drain()
    elif content_length > 0:
        remaining = content_length
        while remaining > 0:
            chunk = await client_reader.read(min(_CHUNK, remaining))
            if not chunk:
                break
            up_writer.write(chunk)
            await up_writer.drain()
            remaining -= len(chunk)


async def _forward_http_response(
    up_reader: asyncio.StreamReader, client_writer: asyncio.StreamWriter
) -> None:
    while data := await up_reader.read(_CHUNK):
        client_writer.write(data)
        await client_writer.drain()
    if client_writer.can_write_eof():
        with contextlib.suppress(OSError):
            client_writer.write_eof()


async def _relay_http(
    client: _StreamPair,
    upstream: _StreamPair,
    head_bytes: bytes,
    request_headers: tuple[tuple[str, str], ...],
) -> None:
    try:
        async with asyncio.TaskGroup() as group:
            sending = group.create_task(
                _forward_http_request(client.reader, upstream.writer, head_bytes, request_headers)
            )
            await _forward_http_response(upstream.reader, client.writer)
            if not sending.done():
                sending.cancel()
    except* OSError:
        pass


def _content_length(headers: tuple[tuple[str, str], ...]) -> int:
    for name, value in headers:
        if name.lower() == "content-length":
            return int(value) if value.isdigit() else 0
    return 0


async def _write_response(
    writer: asyncio.StreamWriter,
    status: int,
    reason: str,
    body: str,
    *,
    extra_headers: Sequence[tuple[str, str]] = (),
) -> None:
    encoded = body.encode("utf-8")
    lines = [
        f"HTTP/1.1 {status} {reason}",
        "Content-Type: text/plain; charset=utf-8",
        f"Content-Length: {len(encoded)}",
        "Connection: close",
        *(f"{k}: {v}" for k, v in extra_headers),
    ]
    writer.write(("\r\n".join(lines) + "\r\n\r\n").encode("latin-1") + encoded)
    with contextlib.suppress(OSError):
        await writer.drain()


async def _closed(writer: asyncio.StreamWriter) -> None:
    writer.close()
    try:
        async with asyncio.timeout(_CLOSE_SECONDS):
            await writer.wait_closed()
    except TimeoutError:
        writer.transport.abort()
    except OSError:
        pass
