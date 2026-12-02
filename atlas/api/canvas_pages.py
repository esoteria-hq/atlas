"""A Canvas's page: a version drawn by the kit's runtime, both inline, as the desktop's sealed
frame draws it (desktop/src/main/canvas-frames.ts), served under a policy that sandboxes the page
to scripts alone (an origin of its own, no forms, no popups) and loads nothing from anywhere, so
it reaches no network. A share's page frames one at the Canvas's newest version
(.scratch/files-and-documents/issues/21); the website's side pane frames one at `/canvases/<file
id>`, the version that file is, behind the user's sign-in as every engine path is (16). Either
carries the values its live sources last held, and reads nothing (.scratch/live-pages/issues/01)."""

import base64
import html
import json
import re
import sqlite3
from typing import Literal

from fastapi import FastAPI
from fastapi.responses import HTMLResponse, Response

from atlas import paths
from atlas.api import canvas_live
from atlas.store import canvas_images, canvases
from atlas.tools import canvas_sources

type Theme = Literal["light", "dark"]

POLICY = "; ".join(
    (
        "sandbox allow-scripts",
        "default-src 'none'",
        "script-src 'unsafe-inline'",
        "style-src 'unsafe-inline'",
        "img-src data: blob:",
        "font-src data:",
        "form-action 'none'",
        "base-uri 'none'",
        "frame-ancestors 'self'",
        # WebRTC reaches out past connect-src (a STUN lookup), so it is blocked on its own.
        "webrtc 'block'",
    )
)
HEADERS = {
    "Content-Security-Policy": POLICY,
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}

_CLOSING = re.compile(r"</(script)", re.IGNORECASE)


def _in_script(code: str) -> str:
    return _CLOSING.sub(r"<\\/\1", code).replace("<!--", "<\\!--")


def runtime() -> str | None:
    """The kit's runtime as the build wrote it; None where it isn't built."""
    try:
        return paths.canvas_runtime().read_text()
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


def page(
    runtime: str,
    module: str,
    title: str,
    theme: Theme = "light",
    carried: dict[str, object] | None = None,
) -> str:
    """The page drawing `module` (CommonJS, as the engine's compiler writes it) in `theme`, under
    `title`, with what `kept` gives it."""
    named = html.escape(title)
    options = _in_script(json.dumps({"theme": theme, **(carried or {})}))
    return "".join(
        (
            "<!doctype html>",
            f'<html lang="en" data-theme="{theme}"><head><meta charset="utf-8">',
            '<meta name="viewport" content="width=device-width, initial-scale=1">',
            f"<title>{named}</title></head>",
            '<body><div id="canvas"></div>',
            f"<script>{_in_script(runtime)}</script>",
            "<script>window.AtlasCanvas.mount(function (require, exports) {\n",
            _in_script(module),
            f"\n}}, {options});</script>",
            "</body></html>",
        )
    )


def add_canvas_page_routes(app: FastAPI, database: sqlite3.Connection) -> None:
    @app.get("/canvases/{file_id}")
    async def drawn(file_id: str, theme: str = "light") -> Response:
        version = canvases.of_file(database, file_id)
        found = canvases.find(database, version.canvas_id) if version else None
        if version is None or found is None:
            return Response("This Canvas isn't kept any more.", status_code=404)
        kit = runtime()
        if kit is None:
            return Response("This Canvas can't be shown here yet.", status_code=503)
        shown: Theme = "dark" if theme == "dark" else "light"
        drawn_page = page(kit, version.module, found.title, shown, kept(database, found))
        return HTMLResponse(drawn_page, headers=HEADERS)
