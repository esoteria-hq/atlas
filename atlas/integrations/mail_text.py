"""An HTML email as the plain text a reader sees: paragraphs and line breaks kept, markup gone, and
each link's address after its words when asked (`link_addresses`)."""

import re
from html.parser import HTMLParser

_SKIPPED = {"script", "style", "head", "title"}
_LINE = {"br"}
_BLOCK = {"p", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "table"}


# A picture an email's HTML shows from inside the email: src="cid:…".
_INSIDE = re.compile(r"""\bsrc\s*=\s*["']?cid:([^"'\s>]+)""", re.IGNORECASE)


def shown_inside(html: str) -> set[str]:
    """The Content-IDs (lowercased) of the pictures `html` shows from inside its email."""
    return {found.group(1).strip().lower() for found in _INSIDE.finditer(html)}


def html_to_text(html: str, *, link_addresses: bool = False) -> str:
    """With `link_addresses`, a link reads as its words then its address ("our pricing
    (https://example.com/pricing)"); a link whose words are its address reads once."""
    parser = _Text(link_addresses)
    parser.feed(html)
    parser.close()
    text = "".join(parser.pieces)
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r" ?\n ?", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


class _Text(HTMLParser):
    def __init__(self, link_addresses: bool) -> None:
        super().__init__(convert_charrefs=True)
        self.pieces: list[str] = []
        self._skipping = 0
        self._link_addresses = link_addresses
        # The open link's address and where its words start in `pieces`.
        self._link: tuple[str, int] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _SKIPPED:
            self._skipping += 1
        elif tag == "a" and self._link_addresses:
            address = (dict(attrs).get("href") or "").strip()
            self._link = (address, len(self.pieces)) if address else None
        elif tag in _LINE:
            self.pieces.append("\n")
        elif tag in _BLOCK:
            self.pieces.append("\n\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIPPED:
            self._skipping = max(0, self._skipping - 1)
        elif tag == "a" and self._link is not None:
            address, start = self._link
            self._link = None
            words = "".join(self.pieces[start:]).strip()
            if words != address:
                self.pieces.append(f" ({address})" if words else address)
        elif tag in _BLOCK:
            self.pieces.append("\n\n")

    def handle_data(self, data: str) -> None:
        if not self._skipping:
            self.pieces.append(data)
