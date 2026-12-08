"""What a page's Content-Security-Policy lets the browser style it with and run on it, read the way
a browser reads it."""

import base64
import hashlib
import re


def styles_on(page: str) -> set[str]:
    """Each `<style>` element of `page` as the hash source that allows it."""
    return {
        f"'sha256-{base64.b64encode(hashlib.sha256(style.encode()).digest()).decode()}'"
        for style in re.findall(r"<style>(.*?)</style>", page, re.DOTALL | re.IGNORECASE)
    }


def _directives(policy: str) -> dict[str, list[str]]:
    return {
        name: sources
        for name, *sources in (part.split() for part in policy.split(";") if part.strip())
    }


def style_sources(policy: str) -> set[str]:
    """The sources of the policy's `style-src`, or of `default-src` when it names none."""
    directives = _directives(policy)
    return set(directives.get("style-src", directives.get("default-src", [])))


def styled_only_by_its_own_style(page: str, policy: str) -> bool:
    """The browser applies every `<style>` on the page, and no other inline style."""
    allowed = style_sources(policy)
    return "'unsafe-inline'" not in allowed and bool(styles_on(page)) and styles_on(page) <= allowed


def nonce_alone(page: str, policy: str) -> str | None:
    """The nonce that is the only source of the policy's `script-src` and `style-src`, when every
    `<script>` on `page` carries it; None when the policy lets anything else run."""
    directives = _directives(policy)
    scripts, styles = directives.get("script-src"), directives.get("style-src")
    if scripts is None or len(scripts) != 1 or scripts != styles:
        return None
    nonce = re.fullmatch(r"'nonce-([A-Za-z0-9_-]{16,})'", scripts[0])
    tags = re.findall(r"<script\b([^>]*)>", page, re.IGNORECASE)
    if nonce is None or not tags or any(f' nonce="{nonce[1]}"' != tag for tag in tags):
        return None
    return nonce[1]
