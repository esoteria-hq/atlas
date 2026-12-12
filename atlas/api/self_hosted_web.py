"""Self-hosted Web UI routes served directly by `atlas serve`: `/sign-in`, `/app`, and `/web/*`.

The browser authenticates once with the profile token or an `atlas1_...` connect code and keeps
an HttpOnly `SameSite=Strict` cookie (`atlas_token`). Same-origin checks in `atlas.bearer` guard
WebSockets and mutating requests made with the cookie.
"""

import base64
import html
import json
import mimetypes
import os
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path
from typing import cast
from urllib.parse import parse_qs, quote, urlparse

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response

from atlas import paths, sign_in_return
from atlas.api import answer_headers, auth
from atlas.bearer import AUTH_COOKIE, presented_token

SIGN_IN_PATH = "/sign-in"
APP_PATH = "/app"
WEB_PREFIX = "/web/"
_CONNECT_PREFIX = "atlas1_"
_COOKIE_MAX_AGE = 30 * 24 * 3600
_SIGN_IN_STYLE = (
    "body{font-family:system-ui,-apple-system,sans-serif;max-width:26rem;margin:5rem auto;"
    "padding:0 1.25rem;color:#1a1a1a;background:#fafafa}"
    "h1{font-size:1.35rem;margin-bottom:.5rem}"
    "p{color:#555;font-size:.95rem;line-height:1.45}"
    "label{display:block;font-size:.85rem;font-weight:600;margin:1.25rem 0 .4rem}"
    "input[type=password]{width:100%;box-sizing:border-box;padding:.65rem .75rem;"
    "border:1px solid #d4d4d4;border-radius:8px;font-size:.95rem;background:#fff}"
    "button{margin-top:1rem;width:100%;padding:.65rem 1rem;border:0;border-radius:8px;"
    "background:#111;color:#fff;font-size:.95rem;font-weight:600;cursor:pointer}"
    ".err{color:#b91c1c;background:#fef2f2;border:1px solid #fecaca;padding:.6rem .75rem;"
    "border-radius:8px}"
)
_SIGN_IN_CSP = (
    f"default-src 'none'; style-src {sign_in_return.style_source(_SIGN_IN_STYLE)};"
    " form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
)
_SIGN_IN_WINDOW_SECONDS = 60.0
_SIGN_IN_MAX_FAILURES = 10
_APP_PERMISSIONS_POLICY = ", ".join(
    f"{feature}={('(self)' if feature == 'microphone' else '()')}"
    for feature in answer_headers.UNUSED_FEATURES
)


class _SignInThrottle:
    """Sliding-window limiter for failed POST /sign-in attempts per client address."""

    def __init__(
        self,
        # real clock: paces failed sign-in attempts per client address
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._clock = clock
        self._failures: dict[str, deque[float]] = {}

    def retry_after(self, client: str) -> int | None:
        now = self._clock()
        times = self._prune(client, now)
        if len(times) < _SIGN_IN_MAX_FAILURES:
            return None
        wait = _SIGN_IN_WINDOW_SECONDS - (now - times[0])
        return max(1, int(wait) + 1)

    def record_failure(self, client: str) -> None:
        now = self._clock()
        self._prune(client, now).append(now)

    def clear(self, client: str) -> None:
        self._failures.pop(client, None)

    def _prune(self, client: str, now: float) -> deque[float]:
        times = self._failures.setdefault(client, deque())
        cutoff = now - _SIGN_IN_WINDOW_SECONDS
        while times and times[0] <= cutoff:
            times.popleft()
        return times


def _app_csp(request: Request) -> str:
    ws_scheme = "wss" if _is_https(request) else "ws"
    host = (
        request.headers.get("x-forwarded-host", "").split(",")[-1].strip()
        or request.headers.get("host", "").strip()
    )
    connect = f"'self' {ws_scheme}://{host}" if host else "'self'"
    return "; ".join(
        (
            "default-src 'self'",
            "script-src 'self'",
            "style-src 'self' 'unsafe-inline'",
            "img-src 'self' data: blob:",
            "media-src 'self' blob:",
            "frame-src 'self' blob:",
            "worker-src 'self' blob:",
            f"connect-src {connect}",
            "frame-ancestors 'none'",
            "base-uri 'none'",
            "form-action 'self'",
        )
    )


def web_index_file(dist: Path) -> Path | None:
    """Entry HTML inside a built web bundle: Vite writes `dist/web/index.html` (root=desktop),
    while flat bundles may keep `dist/index.html`."""
    for candidate in (dist / "web" / "index.html", dist / "index.html"):
        if candidate.is_file():
            return candidate
    return None


def web_dist_dir() -> Path | None:
    """Location of the built web UI bundle (`web/index.html` or `index.html` plus hashed assets),
    or None if absent."""
    candidates: list[Path] = []
    if configured := os.environ.get("ATLAS_WEB_DIST", "").strip():
        candidates.append(Path(configured))
    candidates.append(paths.checkout() / "desktop" / "web" / "dist")
    candidates.append(paths.checkout() / "atlas" / "web_dist")
    for candidate in candidates:
        if web_index_file(candidate) is not None:
            return candidate
    return None


def _safe_next(target: str | None) -> str:
    if not target:
        return APP_PATH
    cleaned = target.strip()
    if (
        not cleaned.startswith("/")
        or cleaned.startswith("//")
        or "\\" in cleaned
        or any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in cleaned)
    ):
        return APP_PATH
    parsed = urlparse(cleaned)
    if not parsed.scheme and not parsed.netloc:
        return cleaned
    return APP_PATH


def _extract_token(raw: str) -> str:
    candidate = raw.strip()
    if not candidate.startswith(_CONNECT_PREFIX):
        return candidate
    encoded = candidate.removeprefix(_CONNECT_PREFIX)
    padded = encoded + "=" * (-len(encoded) % 4)
    try:
        decoded: object = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode())
    except (ValueError, UnicodeDecodeError):
        return ""
    if not isinstance(decoded, dict):
        return ""
    token = cast(dict[str, object], decoded).get("token")
    return token.strip() if isinstance(token, str) else ""


def _is_https(request: Request) -> bool:
    proto = request.headers.get("x-forwarded-proto", "").split(",")[-1].strip().lower()
    if proto:
        return proto == "https"
    configured = os.environ.get("ATLAS_PUBLIC_URL", "").strip().lower()
    if configured.startswith(("http://", "https://")):
        return configured.startswith("https://")
    return request.url.scheme == "https"


def _sign_in_page(next_path: str, error: str | None = None, status_code: int = 200) -> HTMLResponse:
    error_html = f"<p class='err'>{html.escape(error)}</p>" if error else ""
    body = (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        "<title>Sign in to Atlas</title>"
        f"<style>{_SIGN_IN_STYLE}</style></head><body>"
        "<h1>Sign in to Atlas</h1>"
        "<p>Paste a connect code from <code>atlas connect</code> or your profile token.</p>"
        f"{error_html}"
        f"<form method='post' action='{SIGN_IN_PATH}'>"
        f"<input type='hidden' name='next' value='{html.escape(next_path, quote=True)}'>"
        "<label for='token'>Connect code or token</label>"
        "<input id='token' name='token' type='password' autocomplete='off' required autofocus>"
        "<button type='submit'>Sign in</button>"
        "</form></body></html>"
    )
    return HTMLResponse(
        content=body,
        status_code=status_code,
        headers={
            "Content-Security-Policy": _SIGN_IN_CSP,
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
        },
    )


async def _read_credentials(request: Request) -> tuple[str, str]:
    content_type = request.headers.get("content-type", "").lower()
    raw_body = await request.body()
    if "application/json" in content_type:
        try:
            payload: object = json.loads(raw_body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return "", APP_PATH
        if not isinstance(payload, dict):
            return "", APP_PATH
        fields = cast(dict[str, object], payload)
        raw_token = fields.get("token")
        raw_next = fields.get("next")
        return (
            raw_token if isinstance(raw_token, str) else "",
            _safe_next(raw_next if isinstance(raw_next, str) else None),
        )
    parsed = parse_qs(raw_body.decode("utf-8", errors="replace"), keep_blank_values=False)
    token = (parsed.get("token") or [""])[0]
    next_path = _safe_next((parsed.get("next") or [APP_PATH])[0])
    return token, next_path


def _too_many_sign_ins(request: Request, wait: int) -> Response:
    headers = {"Retry-After": str(wait)}
    if "application/json" in request.headers.get("accept", "").lower():
        return JSONResponse(
            {"error": "Too many sign-in attempts. Wait a moment and try again."},
            status_code=429,
            headers=headers,
        )
    page = _sign_in_page(
        APP_PATH,
        error="Too many sign-in attempts. Wait a moment and try again.",
        status_code=429,
    )
    page.headers["Retry-After"] = str(wait)
    return page


def _serve_web_app(request: Request) -> Response:
    if not auth.is_profile_token(presented_token(request.scope)):
        target = request.url.path
        if request.url.query:
            target = f"{target}?{request.url.query}"
        return RedirectResponse(
            url=f"{SIGN_IN_PATH}?next={quote(target, safe='')}", status_code=302
        )
    dist = web_dist_dir()
    index_html = web_index_file(dist) if dist is not None else None
    if index_html is None:
        return HTMLResponse(
            "<!doctype html><html><body><h1>Web UI not built</h1>"
            "<p>Build the web UI with <code>bun run --cwd desktop web:build</code> "
            "or open Atlas from the desktop app.</p></body></html>",
            status_code=503,
        )
    raw_html = index_html.read_text(encoding="utf-8")
    marker = '<meta name="atlas-self-hosted" content="1">'
    if marker not in raw_html:
        if "</head>" in raw_html:
            raw_html = raw_html.replace("</head>", f"  {marker}\n  </head>", 1)
        else:
            raw_html = marker + raw_html
    return HTMLResponse(
        content=raw_html,
        headers={
            "Cache-Control": "no-store",
            "Content-Security-Policy": _app_csp(request),
            "Permissions-Policy": _APP_PERMISSIONS_POLICY,
            "Referrer-Policy": "same-origin",
            "X-Frame-Options": "DENY",
        },
    )


def add_self_hosted_web_routes(app: FastAPI) -> None:
    """Mount `/sign-in`, `/app`, and `/web/{asset_path:path}` for self-hosted browser access."""
    throttle = _SignInThrottle()

    @app.get(SIGN_IN_PATH, response_model=None)
    async def sign_in_get(request: Request, next: str = APP_PATH) -> Response:
        safe = _safe_next(next)
        if auth.is_profile_token(presented_token(request.scope)):
            return RedirectResponse(url=safe, status_code=302)
        return _sign_in_page(safe)

    @app.post(SIGN_IN_PATH, response_model=None)
    async def sign_in_post(request: Request) -> Response:
        client = request.client.host if request.client else "unknown"
        if (wait := throttle.retry_after(client)) is not None:
            return _too_many_sign_ins(request, wait)
        raw_token, safe = await _read_credentials(request)
        token = _extract_token(raw_token)
        if not auth.is_profile_token(token):
            throttle.record_failure(client)
            if "application/json" in request.headers.get("accept", "").lower():
                return JSONResponse(
                    {"error": "That token or connect code didn't work."}, status_code=401
                )
            return _sign_in_page(
                safe,
                error="That token or connect code didn't work. Run `atlas connect` on the host.",
                status_code=401,
            )
        throttle.clear(client)
        response = RedirectResponse(url=safe, status_code=303)
        response.set_cookie(
            key=AUTH_COOKIE,
            value=token,
            max_age=_COOKIE_MAX_AGE,
            path="/",
            httponly=True,
            samesite="strict",
            secure=_is_https(request),
        )
        return response

    @app.get(APP_PATH, response_model=None)
    async def web_app(request: Request) -> Response:
        return _serve_web_app(request)

    @app.get("/web/{asset_path:path}", response_model=None)
    async def web_asset(asset_path: str) -> Response:
        dist = web_dist_dir()
        if dist is None:
            return Response(status_code=404)
        if not asset_path or ".." in Path(asset_path).parts:
            return Response(status_code=404)
        root = dist.resolve()
        try:
            candidate = (root / asset_path).resolve()
            candidate.relative_to(root)
        except (OSError, ValueError):
            return Response(status_code=404)
        if not candidate.is_file():
            return Response(status_code=404)
        media_type, _ = mimetypes.guess_type(str(candidate))
        headers = {"Cache-Control": "public, max-age=31536000, immutable"}
        if candidate.name == "index.html":
            headers = {"Cache-Control": "no-store"}
        return FileResponse(candidate, media_type=media_type, headers=headers)
