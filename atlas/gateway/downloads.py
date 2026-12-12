"""`GET /download`: Atlas for Mac, free to anyone, no sign-in
(docs/specs/2026-10-10-desktop-updates-and-releases.md). One page a person who hears about Atlas
lands on and gets it from: the Mac app, for Apple chip and Intel alike, at its fixed address under
the downloads address in the gateway's settings, always the newest release; what its first launch
does (sign in or skip, then Atlas sets itself up on the Mac,
docs/adr/2026-11-30-the-mac-apps-first-launch-sets-up-a-self-hosted-atlas.md); and the one line a
developer installs Atlas with on a Mac or Linux
(docs/adr/2026-11-29-a-self-hosted-atlas-installs-with-one-command.md). esoteria.ai's own Download
button links the same file. Invite pages and the Builder's letters send a guest here too.
"""

import html
from collections.abc import Callable

from starlette.responses import Response
from starlette.types import Receive, Scope, Send

from atlas.browsing_place import INSTALL_LINE
from atlas.gateway import pages, settings

PATH = "/download"
# Where the installer gets Atlas's code (scripts/install.sh's DEFAULT_SOURCE; a test holds them
# equal).
CODE = "https://github.com/esoteria-hq/atlas"


def handles(scope: Scope) -> bool:
    return scope["type"] == "http" and scope["method"] in ("GET", "HEAD") and scope["path"] == PATH


def mac_app(downloads: str) -> str:
    """The Mac app's always-newest installer at the downloads address."""
    return f"{downloads}/stable/darwin/universal/Atlas-latest.dmg"


async def answer(
    scope: Scope, receive: Receive, send: Send, read: Callable[[], settings.Settings]
) -> int:
    downloads = read().downloads
    if downloads is None:
        app = (
            "<p>The Mac app isn't published yet.</p>"
            "<a class='button' href='/sign-in'>Use Atlas in your browser</a>"
        )
    else:
        app = (
            "<p>Your sales agent. It works through your mail, calendar and apps, and brings you"
            " what needs you.</p>"
            f"<a class='button primary' href='{html.escape(mac_app(downloads))}' download>"
            "Download for Mac</a>"
            "<p class='small'>Free. Or <a href='/sign-in'>use Atlas in your browser</a> with your"
            " work account.</p>"
            "<h2>What happens next</h2><ol>"
            "<li>Open the download and drag Atlas to Applications, then open Atlas.</li>"
            "<li>Sign in with your work account to run Atlas in Esoteria's cloud, or skip to run"
            " it free on your Mac.</li>"
            "<li>On your Mac, Atlas sets itself up in about a minute. Then choose your Claude or"
            " ChatGPT plan, or an AI key.</li></ol>"
            "<h2>What you need</h2><ul>"
            "<li>A Mac with Apple silicon or Intel, on macOS 13 or later.</li>"
            "<li>To run Atlas on your Mac, a Claude or ChatGPT plan, or an AI key.</li></ul>"
        )
    body = (
        f"<div class='download'><h1>Atlas for Mac</h1>{app}"
        "<h2>For developers and servers</h2>"
        "<p>Install Atlas on a Mac or Linux with one line:</p>"
        f"<div class='command'><code id='install-line'>{html.escape(INSTALL_LINE)}</code>"
        "<button type='button' class='copy' data-copies='install-line' aria-live='polite'>"
        "Copy</button></div>"
        f"<p class='small'>The code is at <a href='{CODE}'>{CODE.removeprefix('https://')}</a>.</p>"
        "<p class='small licence'>Atlas is open source under the Apache 2.0 licence. The Atlas"
        " name and logo are Esoteria's.</p></div>"
        f"{_COPY}"
    )
    response: Response = pages.page("Download", body)
    response.headers["Cache-Control"] = "public, max-age=300"
    await response(scope, receive, send)
    return 200


# Copy puts the line on the clipboard and says so; where the browser refuses, it selects the line
# for the person to copy.
_COPY = (
    "<script>for (const key of document.querySelectorAll('button[data-copies]')) {"
    " const line = document.getElementById(key.dataset.copies);"
    " key.addEventListener('click', async () => {"
    " try { await navigator.clipboard.writeText(line.textContent); key.textContent = 'Copied'; }"
    " catch { getSelection().selectAllChildren(line); key.textContent = 'Selected'; }"
    " setTimeout(() => { key.textContent = 'Copy'; }, 2000); }); }"
    "</script>"
)
