"""Sharing a file or Canvas: `share.create`, `share.list`, `share.revoke` and the shared page."""

import html
import os
import sqlite3
import stat
from collections.abc import Callable, Iterator
from datetime import datetime
from typing import Protocol
from urllib.parse import quote

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, Response, StreamingResponse

from atlas import config, no_follow, paths
from atlas.api import canvas_pages
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.contracts.shares import (
    ShareCreateParams,
    ShareCreateResult,
    ShareListResult,
    ShareRevokeParams,
    ShareRevokeResult,
    ShareTarget,
    ShareView,
)
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.bearer import VIEWER_HEADER
from atlas.sign_in_return import SHARE_PREFIX, style_source
from atlas.store import canvases, file_shares, published_files


class _Clocked(Protocol):
    def clock(self) -> datetime: ...


class Connection(Protocol):
    """What the share calls use of a socket: its database, clock, and the address people other
    than the user reach this server at, which a share's link starts with (None where there is
    none: a self-hosted Atlas's app reaches its engine at its own computer's address)."""

    @property
    def database(self) -> sqlite3.Connection: ...
    @property
    def accounts(self) -> _Clocked: ...
    @property
    def public_address(self) -> str | None: ...


# Where nobody else can reach Atlas, a link would open only on the user's own computer, so none is
# made: Share offers Download there.
UNREACHABLE = "Links need Atlas to be reachable from the internet."


_POLICY = "default-src 'none'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'"


def _public_address(connection: Connection) -> str | None:
    """Where people other than the user open a share; None on a self-hosted Atlas, even one behind
    a proxy of the user's own, where no gateway proves who opens it (`VIEWER_HEADER`)."""
    return connection.public_address if config.capabilities().public_file_shares else None


def _now(connection: Connection) -> float:
    return connection.accounts.clock().timestamp()


def _target(database: sqlite3.Connection, target: ShareTarget) -> file_shares.Target:
    if published_files.find(database, target.file_id) is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "This file isn't kept any more.")
    return file_shares.target_of(database, target.file_id)


def view(share: file_shares.Share, public_address: str) -> ShareView:
    return ShareView(
        id=share.id,
        kind=share.kind,
        people=share.people,
        url=f"{public_address}{SHARE_PREFIX}{share.token}",
        created_at=share.created_at,
        expires_at=share.expires_at,
    )


async def create(connection: Connection, params: ShareCreateParams) -> ShareCreateResult:
    public_address = _public_address(connection)
    if public_address is None:
        raise RpcError(RpcErrorCode.NOTHING_CHANGED, UNREACHABLE)
    try:
        share = file_shares.make(
            connection.database,
            config.profile_name(),
            _target(connection.database, params),
            people=params.people,
            expires_in_days=params.expires_in_days,
            now=_now(connection),
        )
    except file_shares.Refused as refused:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(refused)) from refused
    connection.database.commit()
    return ShareCreateResult(share=view(share, public_address))


async def listing(connection: Connection, params: ShareTarget) -> ShareListResult:
    target = _target(connection.database, params)
    public_address = _public_address(connection)
    if public_address is None:
        return ShareListResult(shares=[], reachable=False)
    now = _now(connection)
    return ShareListResult(
        shares=[
            view(share, public_address)
            for share in file_shares.of(connection.database, target)
            if share.opens_at(now)
        ],
        reachable=True,
    )


async def revoke(connection: Connection, params: ShareRevokeParams) -> ShareRevokeResult:
    revoked = file_shares.revoke(connection.database, params.id, _now(connection))
    connection.database.commit()
    return ShareRevokeResult(revoked=revoked)


def add_share_routes(
    app: FastAPI, database: sqlite3.Connection, clock: Callable[[], datetime]
) -> None:
    @app.get(
        SHARE_PREFIX + "{link}",
        response_class=HTMLResponse,
        responses={200: {"content": {"*/*": {}}, "description": "Its page, or its file"}},
    )
    async def opened(link: str, request: Request) -> Response:
        """No share opens on a self-hosted Atlas: no gateway sets `VIEWER_HEADER` there, so the
        viewer a request names is nobody's word."""
        share = (
            file_shares.by_token(database, link)
            if config.capabilities().public_file_shares
            else None
        )
        now = clock().timestamp()
        if share is None or not share.opens_at(now):
            return _page("This share has ended", "Ask whoever sent it for a new one.", 404)
        viewer = request.headers.get(VIEWER_HEADER)
        if not share.lets_in(viewer, now):
            if viewer is None:
                sign_in = f"/sign-in?next={quote(SHARE_PREFIX + link, safe='/')}"
                return _page(
                    "Sign in to open it",
                    "It was shared with you by email. Sign in with that email to open it.",
                    401,
                    link=(sign_in, "Sign in"),
                )
            return _page(
                "This was shared with someone else",
                f"You're signed in as {viewer}. Sign in with the email it was shared with.",
                403,
                link=(f"/sign-in?next={quote(SHARE_PREFIX + link, safe='/')}", "Sign in again"),
            )
        if_none_match = request.headers.get("if-none-match")
        if share.canvas_id is not None:
            # Opened at top level, the sealed page could navigate its own window.
            drawn = request.query_params.get("drawn") == "1"
            framed = request.headers.get("sec-fetch-dest") == "iframe"
            return _canvas(
                database,
                share.canvas_id,
                link,
                drawn=drawn and framed,
                if_none_match=if_none_match,
            )
        file = published_files.find(database, share.file_id or "")
        if file is None:
            return _gone()
        if request.query_params.get("download") == "1":
            return _download(file, if_none_match=if_none_match)
        kept = paths.published_dir() / file.id
        if kept.is_symlink() or not kept.is_file():
            return _gone()
        return _page(
            file.name,
            "Shared with you from Atlas.",
            200,
            link=(f"{SHARE_PREFIX}{link}?download=1", "Download"),
        )


def _download(file: published_files.PublishedFile, *, if_none_match: str | None = None) -> Response:
    try:
        descriptor = no_follow.open_file(paths.published_dir() / file.id, os.O_RDONLY)
    except OSError:
        return _gone()
    stream = os.fdopen(descriptor, "rb")
    found = os.fstat(stream.fileno())
    if not stat.S_ISREG(found.st_mode):
        stream.close()
        return _gone()

    etag = (
        f'"{file.digest[:32]}"'
        if found.st_size == file.size
        else f'W/"{found.st_size:x}-{found.st_mtime_ns:x}"'
    )
    if canvas_pages.etag_matches(if_none_match, etag):
        stream.close()
        return Response(
            status_code=304,
            headers={
                "ETag": etag,
                "Content-Security-Policy": _POLICY,
                "Cache-Control": "no-store",
            },
        )

    def chunks() -> Iterator[bytes]:
        with stream:
            while chunk := stream.read(1_048_576):
                yield chunk

    return StreamingResponse(
        chunks(),
        media_type=file.media_type,
        headers={
            "Content-Length": str(found.st_size),
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(file.name)}",
            "Content-Security-Policy": _POLICY,
            "ETag": etag,
            "Cache-Control": "no-store",
        },
    )


def _canvas(
    database: sqlite3.Connection,
    canvas_id: str,
    link: str,
    *,
    drawn: bool,
    if_none_match: str | None = None,
) -> Response:
    found = canvases.find(database, canvas_id)
    kit = canvas_pages.runtime()
    if found is None or found.current is None:
        return _page("This share has ended", "The Canvas isn't kept any more.", 404)
    if kit is None:
        return _page(found.title, "This Canvas can't be shown here yet.", 503)
    if drawn:
        return canvas_pages.or_not_modified(
            canvas_pages.drawn(
                kit,
                found.current.module,
                found.title,
                carried=canvas_pages.kept(database, found),
            ),
            if_none_match,
        )
    title = html.escape(found.title)
    body = (
        "<!doctype html><html lang=en><head><meta charset=utf-8>"
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{title}</title><style>{_FRAMING_STYLE}</style></head>"
        f'<body><iframe src="{SHARE_PREFIX}{html.escape(link)}?drawn=1" title="{title}" '
        'sandbox="allow-scripts"></iframe></body></html>'
    )
    return HTMLResponse(
        body,
        headers={
            "Content-Security-Policy": _FRAMING_POLICY,
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
        },
    )


def _gone() -> Response:
    return _page("This share has ended", "The file isn't kept any more.", 404)


def _page(title: str, said: str, status: int, *, link: tuple[str, str] | None = None) -> Response:
    key = f'<p><a href="{html.escape(link[0])}">{html.escape(link[1])}</a></p>' if link else ""
    body = (
        "<!doctype html><html lang=en><head><meta charset=utf-8>"
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{html.escape(title)}</title><style>{_STYLE}</style></head>"
        f"<body><main><h1>{html.escape(title)}</h1><p>{html.escape(said)}</p>{key}</main></body>"
        "</html>"
    )
    return HTMLResponse(
        body,
        status_code=status,
        headers={
            "Content-Security-Policy": _PAGE_POLICY,
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
        },
    )


_FRAMING_STYLE = "html,body,iframe{margin:0;width:100%;height:100%;border:0;display:block}"
_STYLE = (
    "body{margin:0;font:15px/1.55 system-ui,-apple-system,sans-serif;color:#121117;"
    "background:#f3f2f4}main{max-width:560px;margin:12vh auto;padding:32px;background:#fff;"
    "border-radius:12px;box-shadow:0 0 0 1px rgba(18,17,23,.12)}h1{font-size:22px;margin:0 0 8px;"
    "overflow-wrap:anywhere}a{display:inline-block;margin-top:8px;padding:8px 14px;border-radius:"
    "8px;background:#121117;color:#fff;text-decoration:none}"
)
_PAGE_POLICY = f"{_POLICY}; style-src {style_source(_STYLE)}"
_FRAMING_POLICY = f"{_POLICY}; style-src {style_source(_FRAMING_STYLE)}; frame-src 'self'"


SHARE_ANSWERS = (
    rpc(
        "share.create",
        create,
        ("Share a file or Canvas with named people, or as a link that ends; its address."),
    ),
    rpc("share.list", listing, "The shares of a file or Canvas open now, the newest first."),
    rpc("share.revoke", revoke, "Stop a share at once."),
)
