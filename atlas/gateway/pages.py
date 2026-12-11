"""The pages the gateway shows itself (sign-in, a desktop's sign-in, the Plan's, the download):
one frame in the Atlas look the app has (its paper, ink and mark), light or dark as the computer
is, and the small forms they post back, read with a cap."""

import html
from urllib.parse import parse_qs

from starlette.requests import Request
from starlette.responses import HTMLResponse

from atlas.gateway.brand import MARK


def page(title: str, body: str, status: int = 200) -> HTMLResponse:
    """The page `frame` makes, as the answer."""
    return HTMLResponse(frame(title, body), status_code=status)


async def form(request: Request, most_bytes: int = 8192) -> dict[str, list[str]] | None:
    """The posted form's fields; None for a body that isn't a form, or runs past `most_bytes`."""
    if not request.headers.get("content-type", "").startswith("application/x-www-form-urlencoded"):
        return None
    body = b""
    async for chunk in request.stream():
        body += chunk
        if len(body) > most_bytes:
            return None
    return parse_qs(body.decode("utf-8", "replace"))


def frame(title: str, body: str) -> str:
    """A whole page titled `title`, `body` its HTML as given (escape what it quotes)."""
    return _document(
        f"{html.escape(title)} · Atlas",
        "<meta name='viewport' content='width=device-width, initial-scale=1'>",
        "<main>",
        body,
    )


def home_screen_page(name: str, head: str, body: str) -> HTMLResponse:
    """A page made to be saved to a phone's home screen as `name`: it opens on its own there, at
    the phone's width, and can't be zoomed. `head` adds its icon and manifest links."""
    shown = html.escape(name, quote=True)
    return HTMLResponse(
        _document(
            shown,
            "<meta name='viewport' content='width=device-width, initial-scale=1, maximum-scale=1,"
            " user-scalable=no, viewport-fit=cover'>\n"
            f"<meta name='apple-mobile-web-app-title' content='{shown}'>\n"
            "<meta name='apple-mobile-web-app-capable' content='yes'>\n"
            "<meta name='mobile-web-app-capable' content='yes'>\n"
            "<meta name='robots' content='noindex'>\n"
            f"{head}",
            "<main class='home-screen'>",
            body,
        )
    )


def _document(title: str, head: str, main: str, body: str) -> str:
    return (
        "<!doctype html>\n<html lang='en'><head><meta charset='utf-8'>\n"
        f"{head}\n<title>{title}</title>\n{_STYLE}</head>\n"
        f"<body>{main}\n<p class='lockup'>{MARK}<span>Atlas</span></p>\n{body}\n</main></body>"
        "</html>\n"
    )


_STYLE = """<style>
:root { color-scheme: light dark; --paper: #f3f2f4; --paper-2: #ffffff; --paper-3: #ebeaee;
  --ink: #121117; --ink-2: #3f3d46; --ink-3: #66636e; --hair: rgba(18, 17, 23, 0.12);
  --provider-ink: #1f1f1f; --provider-line: #747775; --provider-paper: #ffffff; }
@media (prefers-color-scheme: dark) {
  :root { --paper: #121117; --paper-2: #1c1b22; --paper-3: #26252d; --ink: #f1f0f4;
    --ink-2: #c9c7d1; --ink-3: #9a98a5; --hair: rgba(241, 240, 244, 0.16);
    --provider-ink: #e3e3e3; --provider-line: #8e918f; --provider-paper: #131314; }
  .mark circle[fill='#121117'] { fill: #f1f0f4; }
}
body { margin: 0; min-height: 100vh; display: grid; place-items: center; background: var(--paper);
  color: var(--ink); font: 15px/1.55 "Satoshi", system-ui, -apple-system, "Segoe UI", sans-serif; }
main { width: min(380px, calc(100vw - 32px)); padding: 48px 0; }
.lockup { display: flex; align-items: center; gap: 10px; margin: 0 0 28px; font-size: 20px;
  font-weight: 500; letter-spacing: -0.02em; }
.mark { width: 30px; height: 30px; }
h1 { font-size: 28px; line-height: 1.2; font-weight: 400; letter-spacing: -0.02em;
  margin: 0 0 8px; }
p { color: var(--ink-2); margin: 0 0 16px; }
.price { font-size: 22px; color: var(--ink); }
.button { display: flex; align-items: center; justify-content: center; gap: 10px; margin: 10px 0;
  padding: 12px 16px; border: 1px solid var(--hair); border-radius: 999px;
  background: var(--paper-2);
  color: var(--ink); text-decoration: none; text-align: center; font: inherit; font-weight: 500; }
.button:hover { border-color: var(--ink-3); }
.button:focus-visible { outline: 2px solid var(--ink); outline-offset: 2px; }
.notice { padding: 12px 16px; border-radius: 12px; background: var(--paper-3); color: var(--ink); }
.small { font-size: 13px; color: var(--ink-3); }
div.small { margin: 0 0 16px; }
a { color: inherit; }
label { display: block; margin: 12px 0 4px; font-size: 14px; }
input, textarea { box-sizing: border-box; width: 100%; padding: 10px 12px;
  border: 1px solid var(--hair); border-radius: 12px; background: var(--paper-2);
  color: inherit; font: inherit; }
button.button { width: 100%; background: var(--ink); color: var(--paper-2);
  border-color: var(--ink); cursor: pointer; }
.unseen { position: absolute; left: -9999px; }
form.inline { display: inline; }
button.link { width: auto; margin: 0; padding: 0; border: 0; background: none; color: var(--ink-3);
  font: inherit; text-decoration: underline; cursor: pointer; }
/* The wait between paying and Atlas: each stage a tick, the one under way an open ring. */
.ticks { list-style: none; margin: 20px 0; padding: 0; display: grid; gap: 12px; }
.ticks li { display: flex; align-items: center; gap: 10px; color: var(--ink-3); }
.ticks li::before { content: ""; width: 18px; height: 18px; border-radius: 50%; flex: none;
  box-sizing: border-box; border: 1.5px solid var(--hair); }
.ticks li.done { color: var(--ink); }
.ticks li.done::before { content: "✓"; display: grid; place-items: center; font-size: 11px;
  background: var(--ink); color: var(--paper-2); border-color: var(--ink); }
.ticks li.now { color: var(--ink); font-weight: 500; }
.ticks li.now::before { border-color: var(--ink); border-top-color: transparent;
  animation: turn 1s linear infinite; }
@keyframes turn { to { transform: rotate(360deg); } }
@media (prefers-reduced-motion: reduce) { .ticks li.now::before { animation: none; } }
/* Sign-in: centred, the mark over a big heading, each provider a pill with its logo at the left. */
main:has(.centered) .lockup { flex-direction: column; gap: 6px; margin-bottom: 18px; }
main:has(.centered) .mark { width: 44px; height: 44px; }
main:has(.centered) .lockup span { display: none; }
.centered { text-align: center; }
.centered h1 { font-size: 34px; font-weight: 400; letter-spacing: -0.03em; margin-bottom: 10px; }
.centered .small { margin-top: 28px; }
.centered > p:first-of-type { margin-bottom: 28px; }
.provider { position: relative; height: 50px; margin: 12px 0; padding: 0 52px; border-radius: 999px;
  color: var(--provider-ink); border-color: var(--provider-line); background: var(--provider-paper);
  font-weight: 600; }
.provider-mark { position: absolute; left: 22px; width: 20px; height: 20px; }
/* The download page: wider, a heading per part, the Mac app an ink key, the install line a box
   with its Copy key, the licence under a hairline. */
main:has(.download) { width: min(520px, calc(100% - 32px)); }
.download h2 { margin: 28px 0 8px; font-size: 15px; font-weight: 500; letter-spacing: -0.01em; }
.download ol, .download ul { margin: 0 0 16px; padding-left: 20px; color: var(--ink-2); }
.download li { margin: 0 0 6px; }
.button.primary { padding: 14px 16px; background: var(--ink); color: var(--paper-2);
  border-color: var(--ink); font-size: 16px; }
.button.primary:hover { border-color: var(--ink); opacity: 0.88; }
.command { display: flex; align-items: flex-start; gap: 10px; margin: 0 0 10px;
  padding: 10px 10px 10px 14px; border: 1px solid var(--hair); border-radius: 12px;
  background: var(--paper-2); }
.command code { flex: 1; min-width: 0; padding-top: 3px; color: var(--ink); overflow-wrap: anywhere;
  font: 13px/1.5 ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }
.copy { flex: none; padding: 4px 12px; border: 1px solid var(--hair); border-radius: 999px;
  background: var(--paper-3); color: var(--ink); font: inherit; font-size: 13px; font-weight: 500;
  cursor: pointer; }
.copy:hover { border-color: var(--ink-3); }
.copy:focus-visible { outline: 2px solid var(--ink); outline-offset: 2px; }
.licence { margin-top: 28px; padding-top: 16px; border-top: 1px solid var(--hair); }
/* An invite link's QR code: white whatever the look, so a camera reads it. */
.qr { display: block; width: 100%; height: auto; margin: 0 0 16px; border-radius: 14px;
  shape-rendering: crispEdges; }
/* A page saved to a phone's home screen: the QR as big as the screen lets it be. */
main.home-screen { width: min(460px, calc(100vw - 32px)); box-sizing: border-box;
  padding: max(24px, env(safe-area-inset-top)) 0 max(24px, env(safe-area-inset-bottom));
  text-align: center; }
main.home-screen .lockup { justify-content: center; margin-bottom: 20px; }
main.home-screen .qr { width: min(100%, calc(100svh - 230px)); min-width: 200px;
  margin: 0 auto 20px; }
main.home-screen h1 { font-size: 26px; text-wrap: balance; }
html:has(main.home-screen) { -webkit-text-size-adjust: 100%; touch-action: manipulation; }
</style>"""
