"""An email's few marks, as the user sees them on its card and as it goes: paragraphs, line breaks,
bullets, numbered lines, **bold**, [words](https://link) and bare https links. It goes as both HTML
and plain text; anything else is the user's words, kept as typed, and nothing the body says becomes
HTML of its own. The user's own signature goes under the body, and a campaign Atlas runs adds its
footer last (`atlas.business_address`)."""

import html
import re

from atlas.integrations.mail_text import html_to_text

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


def to_plain(body: str, signature: str = "", footer: str = "") -> str:
    """The body for a mail app without HTML: its marks left out, a link with words as the words
    and then the link; then the signature's words; then the footer's lines."""
    text = _LINK.sub(lambda m: f"{m.group(1)} ({m.group(2)})", _HEADING.sub(r"\1", body))
    text = _ITALIC.sub(lambda m: m.group(1) or m.group(2), _BOLD.sub(lambda m: m.group(1), text))
    words = html_to_text(signature) if signature else ""
    signed = f"{text}\n\n-- \n{words}" if words else text
    return f"{signed}\n\n{footer.strip()}" if footer.strip() else signed


def to_html(body: str, signature: str = "", footer: str = "") -> str:
    """The body as HTML: each paragraph, list and line as the user sees it on the card; then the
    signature as their mail service keeps it; then the footer's lines, small and grey."""
    blocks = [
        block
        for paragraph in re.split(r"\n\s*\n", _HEADING.sub(r"**\1**", body).strip("\n"))
        for block in _blocks(paragraph)
    ]
    signed = f'<br><div class="signature">{signature}</div>' if signature.strip() else ""
    lines = "<br>".join(html.escape(line) for line in footer.strip().splitlines())
    ended = (
        f'<p class="footer" style="color: #6b6b6b; font-size: 12px;">{lines}</p>' if lines else ""
    )
    return (
        '<div style="font-family: -apple-system, Helvetica, Arial, sans-serif; '
        'font-size: 14px; line-height: 1.5;">' + "".join(blocks) + signed + ended + "</div>"
    )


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
