"""Safe DOM extraction for QR-only sign-in pages on the cloud computer."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import cast
from urllib.parse import parse_qs, unquote, urlparse

# Read-only DOM inspection for explicit QR sign-in data attributes, QR generator image URLs,
# and sign-in deep links on QR-only verification screens (never reads password/input values).
QR_DOM_PROBE_JS = r"""
() => {
  const candidates = [];
  const push = (value) => {
    if (typeof value === "string" && value.trim().length >= 8 && value.trim().length <= 1024) {
      candidates.push(value.trim());
    }
  };
  const attrs = [
    "data-qr", "data-qr-url", "data-qr-value", "data-challenge-url", "data-signin-url",
  ];
  for (const attr of attrs) {
    for (const el of document.querySelectorAll(`[${attr}]`)) {
      push(el.getAttribute(attr));
    }
  }
  for (const img of document.querySelectorAll("img[alt], img[src]")) {
    const alt = (img.getAttribute("alt") || "").toLowerCase();
    const src = img.getAttribute("src") || "";
    if (alt.includes("qr") || src.toLowerCase().includes("qr")) {
      push(src);
    }
  }
  for (const link of document.querySelectorAll("a[href]")) {
    const href = link.getAttribute("href") || "";
    const low = href.toLowerCase();
    if (low.startsWith("https://") && (low.includes("qr") || low.includes("verifyaccount"))) {
      push(href);
    }
  }
  return candidates.slice(0, 12);
}
"""


def extract_signin_url_from_candidates(candidates: list[str]) -> str | None:
    """Return the first safe HTTPS sign-in URL from raw DOM candidates (unwrapping QR image query
    parameters such as `?data=https%3A%2F%2F...` when present)."""
    for raw in candidates:
        text = raw.strip()
        if not text:
            continue
        parsed = urlparse(text)
        if parsed.scheme.lower() != "https" or not parsed.netloc:
            continue
        if parsed.username or parsed.password:
            continue
        # If an image src is a QR renderer URL carrying `?data=https://...` or `?chl=https://...`,
        # unwrap the embedded sign-in target URL.
        query = parse_qs(parsed.query)
        for key in ("data", "chl", "text", "url", "qr"):
            values = query.get(key)
            if not values:
                continue
            inner = unquote(values[0]).strip()
            inner_parsed = urlparse(inner)
            if (
                inner_parsed.scheme.lower() == "https"
                and inner_parsed.netloc
                and not inner_parsed.username
                and not inner_parsed.password
            ):
                return inner
        return text
    return None


async def probe_page_qr_url(
    evaluate: Callable[[str], Awaitable[object]],
) -> str | None:
    """Run the read-only QR probe against a page evaluator and return a safe HTTPS sign-in URL."""
    try:
        raw = await evaluate(QR_DOM_PROBE_JS)
    except (RuntimeError, ValueError, TypeError, OSError):
        return None
    if not isinstance(raw, list):
        return None
    items: list[object] = cast(list[object], raw)
    strings = [item for item in items if isinstance(item, str)]
    return extract_signin_url_from_candidates(strings)
