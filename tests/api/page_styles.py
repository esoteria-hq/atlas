"""What a page's Content-Security-Policy lets the browser style it with, read the way a browser
reads it."""

import base64
import hashlib
import re


def styles_on(page: str) -> set[str]:
    """Each `<style>` element of `page` as the hash source that allows it."""
    return {
        f"'sha256-{base64.b64encode(hashlib.sha256(style.encode()).digest()).decode()}'"
        for style in re.findall(r"<style>(.*?)</style>", page, re.DOTALL)
    }


def style_sources(policy: str) -> set[str]:
    """The sources of the policy's `style-src`, or of `default-src` when it names none."""
    directives = {
        name: sources
        for name, *sources in (part.split() for part in policy.split(";") if part.strip())
    }
    return set(directives.get("style-src", directives.get("default-src", [])))


def styled_only_by_its_own_style(page: str, policy: str) -> bool:
    """The browser applies every `<style>` on the page, and no other inline style."""
    allowed = style_sources(policy)
    return "'unsafe-inline'" not in allowed and bool(styles_on(page)) and styles_on(page) <= allowed
