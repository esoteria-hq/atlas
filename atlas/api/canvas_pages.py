"""A Canvas's page, served sandboxed to scripts alone so it reaches no network."""

import base64
import hashlib
import html
import json
import re
import secrets
import sqlite3
from dataclasses import dataclass
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, Response

from atlas import paths
from atlas.api import canvas_live
from atlas.store import canvas_images, canvases
from atlas.tools import canvas_sources

type Theme = Literal["light", "dark"]


def _policy(nonce: str) -> str:
    """Runs only the page's own two scripts and the style the runtime adds, which carry `nonce`."""
    return "; ".join(
        (
            "sandbox allow-scripts",
            "default-src 'none'",
            f"script-src 'nonce-{nonce}'",
            f"style-src 'nonce-{nonce}'",
            "img-src data: blob:",
            "font-src data:",
            "form-action 'none'",
            "base-uri 'none'",
            "frame-ancestors 'self'",
            # WebRTC reaches out past connect-src (a STUN lookup), so it is blocked on its own.
            "webrtc 'block'",
        )
    )


_CLOSING = re.compile(r"</(script)", re.IGNORECASE)


def _in_script(code: str) -> str:
    return _CLOSING.sub(r"<\\/\1", code).replace("<!--", "<\\!--")


def runtime() -> str | None:
    """The kit's runtime as the build wrote it; None where it isn't built."""
    try:
        return paths.canvas_runtime().read_text(encoding="utf-8")
    except OSError:
        return None


def kept(database: sqlite3.Connection, found: canvases.Canvas) -> dict[str, object]:
    """What `found`'s page carries besides its module, as the kit's runtime takes it
    (`MountOptions`): the values its live sources last held, by source id (none is read for
    them), and its pictures as `data:` addresses, by name."""
    try:
        declared = canvas_sources.declared(found.current.source) if found.current else []
    except canvas_sources.Refused:
        declared = []
    pictures: dict[str, str] = {}
    for each in canvas_images.listed(database, found.id):
        held = canvas_images.content(database, found.id, each.name)
        if held is not None:
            pictures[each.name] = f"data:{held[0]};base64,{base64.b64encode(held[1]).decode()}"
    return {
        "sources": {
            shown.id: {"value": shown.value, "asOf": shown.as_of}
            for shown in canvas_live.views(database, found.id, declared)
        },
        "pictures": pictures,
    }


def etag_matches(if_none_match: str | None, etag: str) -> bool:
    """Whether `if_none_match` matches `etag` using RFC 9110 weak comparison."""
    if not if_none_match:
        return False
    target = etag.removeprefix("W/").strip()
    for part in if_none_match.split(","):
        candidate = part.strip()
        if candidate == "*" or candidate.removeprefix("W/").strip() == target:
            return True
    return False


_PRINT_STYLE = (
    "@page{margin:16mm}"
    "html,body{height:auto;overflow:visible;background:#fff;color:#121117}"
    "@media print{"
    "html,body{background:#fff!important;color:#121117!important;"
    "height:auto!important;overflow:visible!important}"
    ":root{--ac-bg:#ffffff!important;--ac-bg-subtle:#f3f2f4!important;"
    "--ac-bg-elevated:#ffffff!important;--ac-text:#121117!important;"
    "--ac-text-2:#3f3d46!important;--ac-text-3:#65626d!important;"
    "--ac-line:rgba(18,17,23,.12)!important;--ac-line-soft:rgba(18,17,23,.08)!important;"
    "--ac-line-strong:rgba(18,17,23,.24)!important}"
    ".ac-collapse,.ac-segmented,.ac-button,.ac-routine-btn,.ac-action-btn,"
    ".ac-map-controls,.ac-scene3d-controls{display:none!important}"
    ".ac-card,.ac-chart,.ac-map,.ac-scene3d,.ac-table tr{break-inside:avoid}"
    "}"
)


@dataclass(frozen=True)
class DrawOptions:
    """Theme, cached values, and share/print mode for a rendered Canvas HTML page."""

    theme: Theme = "light"
    carried: dict[str, object] | None = None
    shared: bool = False
    printable: bool = False


def _etag(runtime: str, module: str, title: str, options: DrawOptions) -> str:
    digest = hashlib.sha256()
    for part in (
        runtime,
        module,
        title,
        options.theme,
        "1" if options.shared else "0",
        "1" if options.printable else "0",
        json.dumps(options.carried or {}, separators=(",", ":"), sort_keys=True),
    ):
        encoded = part.encode()
        digest.update(len(encoded).to_bytes(8, "big"))
        digest.update(encoded)
    return f'W/"{digest.hexdigest()[:32]}"'


def or_not_modified(response: Response, if_none_match: str | None) -> Response:
    """Return a 304 Not Modified response when `if_none_match` matches `response`'s ETag."""
    etag = response.headers.get("etag")
    if etag and etag_matches(if_none_match, etag):
        return Response(
            status_code=304,
            headers={
                "ETag": etag,
                "Cache-Control": "private, no-cache",
            },
        )
    return response


def drawn(
    runtime: str,
    module: str,
    title: str,
    options: DrawOptions | None = None,
) -> Response:
    """The page drawing `module` (CommonJS, as the engine's compiler writes it) with `options`,
    under `title` and a policy of a nonce made for this answer alone."""
    opts = options or DrawOptions()
    etag = _etag(runtime, module, title, opts)
    nonce = secrets.token_urlsafe(18)
    named = html.escape(title)
    mount_options = _in_script(
        json.dumps(
            {
                "theme": opts.theme,
                **(opts.carried or {}),
                "nonce": nonce,
                "shared": opts.shared,
            },
            separators=(",", ":"),
        )
    )
    print_head = f'<style nonce="{nonce}">{_PRINT_STYLE}</style>' if opts.printable else ""
    page = "".join(
        (
            "<!doctype html>",
            f'<html lang="en" data-theme="{opts.theme}"><head><meta charset="utf-8">',
            '<meta name="viewport" content="width=device-width, initial-scale=1">',
            f"<title>{named}</title>{print_head}</head>",
            '<body><div id="canvas"></div>',
            f'<script nonce="{nonce}">{_in_script(runtime)}</script>',
            f'<script nonce="{nonce}">window.AtlasCanvas.mount(function (require, exports) {{\n',
            _in_script(module),
            f"\n}}, {mount_options});</script>",
            "</body></html>",
        )
    )
    return HTMLResponse(
        page,
        headers={
            "Content-Security-Policy": _policy(nonce),
            # It loads only what it carries inline, and opens no window that needs it.
            "Cross-Origin-Opener-Policy": "same-origin",
            "Cross-Origin-Embedder-Policy": "require-corp",
            "ETag": etag,
            "Cache-Control": "private, no-cache",
            "Referrer-Policy": "no-referrer",
        },
    )


def add_canvas_page_routes(app: FastAPI, database: sqlite3.Connection) -> None:
    @app.get("/canvases/{file_id}", response_class=HTMLResponse)
    async def canvas(file_id: str, request: Request, theme: str = "light") -> Response:
        version = canvases.of_file(database, file_id)
        found = canvases.find(database, version.canvas_id) if version else None
        if version is None or found is None:
            return PlainTextResponse("This Canvas isn't kept any more.", status_code=404)
        kit = runtime()
        if kit is None:
            return PlainTextResponse("This Canvas can't be shown here yet.", status_code=503)
        shown: Theme = "dark" if theme == "dark" else "light"
        return or_not_modified(
            drawn(kit, version.module, found.title, DrawOptions(shown, kept(database, found))),
            request.headers.get("if-none-match"),
        )
