"""An email's few marks, as the user sees them on its card and as it goes: paragraphs, line breaks,
bullets, numbered lines, **bold**, [words](https://link) and bare https links. It goes as both HTML
and plain text; anything else is the user's words, kept as typed, and nothing the body says becomes
HTML of its own. The user's own signature goes under the body, and an optional footer goes last."""

import html
import re
from dataclasses import dataclass
from html.parser import HTMLParser

from atlas.integrations.mail_text import html_to_text
from atlas.integrations.mail_unwrap import unwrap_hard_wrapped

_LINK = re.compile(r"\[([^\]\n]+)\]\((https?://[^\s)]+)\)")
_BARE = re.compile(r"(?<![(\w\"'=])(https?://[^\s<>()\[\]]+[^\s<>()\[\].,;:!?'\"])")
_BOLD = re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*")
_BULLET = re.compile(r"^\s*[-*]\s+(.*)$")
_NUMBERED = re.compile(r"^\s*\d+[.)]\s+(.*)$")
_HEADING = re.compile(r"^[ \t]{0,3}#{1,6}[ \t]+(.+?)[ \t#]*$", re.MULTILINE)
_ITALIC = re.compile(
    r"(?<![*\w])\*(?=[^\s*])([^*\n]+?)(?<=[^\s*])\*(?![*\w])"
    r"|(?<![_\w])_(?=[^\s_])([^_\n]+?)(?<=[^\s_])_(?![_\w])"
)


def to_plain(body: str, signature: str = "", footer: str = "", forwarded: str = "") -> str:
    """The body for a mail app without HTML: its marks left out, a link with words as the words
    and then the link; then the signature's words; then any forwarded block; then the footer."""
    body = unwrap_hard_wrapped(body)
    text = _LINK.sub(lambda m: f"{m.group(1)} ({m.group(2)})", _HEADING.sub(r"\1", body))
    text = _ITALIC.sub(lambda m: m.group(1) or m.group(2), _BOLD.sub(lambda m: m.group(1), text))
    words = html_to_text(signature) if signature else ""
    parts: list[str] = []
    if text or not forwarded:
        parts.append(text)
    if words:
        parts.append(f"-- \n{words}")
    if forwarded.strip():
        parts.append(forwarded.strip())
    if footer.strip():
        parts.append(footer.strip())
    return "\n\n".join(parts)


def to_html(body: str, signature: str = "", footer: str = "", forwarded: str = "") -> str:
    """The body as HTML: each paragraph, list and line as the user sees it on the card; then the
    signature as their mail service keeps it; then any forwarded block; then the footer's lines."""
    body = unwrap_hard_wrapped(body)
    blocks = (
        [
            block
            for paragraph in re.split(r"\n\s*\n", _HEADING.sub(r"**\1**", body).strip("\n"))
            for block in _blocks(paragraph)
        ]
        if (body or not forwarded)
        else []
    )
    signed = f'<br><div class="signature">{signature}</div>' if signature.strip() else ""
    fwd = forwarded.strip()
    lines = "<br>".join(html.escape(line) for line in footer.strip().splitlines())
    ended = (
        f'<p class="footer" style="color: #6b6b6b; font-size: 12px;">{lines}</p>' if lines else ""
    )
    return (
        '<div style="font-family: -apple-system, Helvetica, Arial, sans-serif; '
        'font-size: 14px; line-height: 1.5;">' + "".join(blocks) + signed + fwd + ended + "</div>"
    )


@dataclass(frozen=True)
class ForwardedMessage:
    """Fields of an original email formatted into a forwarded block."""

    sender: str
    date: str
    subject: str
    to: str
    cc: str = ""
    text: str = ""
    html: str = ""


def forwarded_plain(message: ForwardedMessage) -> str:
    """A forwarded email header and body as plain text."""
    header_lines = [
        "---------- Forwarded message ---------",
        f"From: {message.sender}",
        f"Date: {message.date}",
        f"Subject: {message.subject}",
        f"To: {message.to}",
        *([f"Cc: {message.cc}"] if message.cc else []),
    ]
    header = "\n".join(header_lines)
    return f"{header}\n\n{message.text.strip()}" if message.text.strip() else header


def forwarded_html(message: ForwardedMessage) -> str:
    """A forwarded email header and body as HTML, with any scripts stripped from original HTML."""
    header_lines = [
        "---------- Forwarded message ---------",
        f"From: {html.escape(message.sender)}",
        f"Date: {html.escape(message.date)}",
        f"Subject: {html.escape(message.subject)}",
        f"To: {html.escape(message.to)}",
        *([f"Cc: {html.escape(message.cc)}"] if message.cc else []),
    ]
    header = '<p style="color: #6b6b6b; font-size: 13px;">' + "<br>".join(header_lines) + "</p>"
    if message.html.strip():
        body = _strip_scripts(message.html)
    else:
        body = f'<div style="white-space: pre-wrap;">{html.escape(message.text.strip())}</div>'
    return (
        '<div class="forwarded" style="margin-top: 16px; padding-left: 12px;'
        f' border-left: 2px solid #d4d4d8;">{header}{body}</div>'
    )


class _ScriptStripper(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self._parts: list[str] = []
        self._skip_depth = 0

    def result(self) -> str:
        return "".join(self._parts)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() == "script":
            self._skip_depth += 1
            return
        if self._skip_depth == 0:
            self._parts.append(self.get_starttag_text() or "")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() == "script":
            return
        if self._skip_depth == 0:
            self._parts.append(self.get_starttag_text() or "")

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "script":
            if self._skip_depth > 0:
                self._skip_depth -= 1
            return
        if self._skip_depth == 0:
            self._parts.append(f"</{tag}>")

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            self._parts.append(data)

    def handle_entityref(self, name: str) -> None:
        if self._skip_depth == 0:
            self._parts.append(f"&{name};")

    def handle_charref(self, name: str) -> None:
        if self._skip_depth == 0:
            self._parts.append(f"&#{name};")


def _strip_scripts(raw: str) -> str:
    stripper = _ScriptStripper()
    stripper.feed(raw)
    stripper.close()
    return stripper.result()


def _blocks(paragraph: str) -> list[str]:
    blocks: list[str] = []
    words: list[str] = []
    listed: tuple[str, list[str]] | None = None
    for line in paragraph.split("\n"):
        bullet, number = _BULLET.match(line), _NUMBERED.match(line)
        item = bullet or number
        tag = "ul" if bullet else "ol"
        if listed and (item is None or listed[0] != tag):
            blocks.append(_list(*listed))
            listed = None
        if item is None:
            words.append(_inline(line))
            continue
        if words:
            blocks.append("<p>" + "<br>".join(words) + "</p>")
            words = []
        listed = listed or (tag, [])
        listed[1].append(_inline(item.group(1)))
    if listed:
        blocks.append(_list(*listed))
    if words:
        blocks.append("<p>" + "<br>".join(words) + "</p>")
    return blocks


def _list(tag: str, items: list[str]) -> str:
    return f"<{tag}>" + "".join(f"<li>{item}</li>" for item in items) + f"</{tag}>"


def _inline(line: str) -> str:
    pieces: list[str] = []
    at = 0
    for match in _LINK.finditer(line):
        pieces.append(_plain_run(line[at : match.start()]))
        words, link = match.group(1), match.group(2)
        pieces.append(f'<a href="{html.escape(link, quote=True)}">{_bold(html.escape(words))}</a>')
        at = match.end()
    pieces.append(_plain_run(line[at:]))
    return "".join(pieces)


def _plain_run(words: str) -> str:
    out: list[str] = []
    at = 0
    for match in _BARE.finditer(words):
        out.append(_bold(html.escape(words[at : match.start()])))
        link = match.group(1)
        out.append(f'<a href="{html.escape(link, quote=True)}">{html.escape(link)}</a>')
        at = match.end()
    out.append(_bold(html.escape(words[at:])))
    return "".join(out)


def _bold(escaped: str) -> str:
    bolded = _BOLD.sub(lambda m: f"<strong>{m.group(1)}</strong>", escaped)
    return _ITALIC.sub(lambda m: f"<em>{m.group(1) or m.group(2)}</em>", bolded)
