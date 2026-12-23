"""The user on OpenRouter's page, for a run on `image-engine.py`: takes the page Atlas opened, which
the stand-in `xdg-open` wrote down, presses Authorize or Deny, and is the browser coming back.

    uv run python .claude/skills/verify-atlas/openrouter_page.py <file of opened pages> approve
    uv run python .claude/skills/verify-atlas/openrouter_page.py <file of opened pages> deny

Run it where the run's ATLAS_HOME is set (`verify exec`). Prints the page it was on without its
state or challenge, then what the browser was shown."""

import html
import os
import re
import secrets
import sys
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit


def come_back(address: str) -> tuple[int, str]:
    try:
        with urllib.request.urlopen(address, timeout=30) as page:
            return page.status, page.read().decode()
    except urllib.error.HTTPError as refused:
        return refused.code, refused.read().decode()


def main() -> None:
    opened, pressed = Path(sys.argv[1]).read_text().splitlines(), sys.argv[2]
    url = next(each for each in reversed(opened) if each.startswith("https://openrouter.ai/auth?"))
    asked = dict(parse_qsl(urlsplit(url).query))
    shown = {name: asked[name] for name in ("callback_url", "key_label", "limit")}
    print("on OpenRouter's page:", shown)
    if pressed == "deny":
        # As OpenRouter's docs say, a no comes back without the state.
        said = {"error": "access_denied"}
    else:
        code = f"or-code-{secrets.token_hex(8)}"
        approved = Path(os.environ["ATLAS_HOME"]) / "stand-in-openrouter-approved"
        approved.write_text(f"{code} {asked['code_challenge']}")
        said = {"code": code, "state": asked["state"]}
    status, page = come_back(f"{asked['callback_url']}?{urlencode(said)}")
    words = re.sub(r"<(style|svg)[\s\S]*?</\1>|<[^>]+>", " ", page)
    print(status, html.unescape(" ".join(words.split())))
    if len(sys.argv) > 3:
        Path(sys.argv[3]).write_text(page)


if __name__ == "__main__":
    main()
