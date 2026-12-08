"""A reply card's thread, read from the user's mailbox: each message's sender, date and opening
words, and any one whole as its sender made it."""

import base64
import html
import re
from dataclasses import dataclass
from html.parser import HTMLParser

import httpcore
import httpx

from atlas.connections import mail
from atlas.connections.reach import Reach
from atlas.integrations.errors import ProviderError
from atlas.integrations.mail_quoted import new_html, new_text, preview
from atlas.integrations.mail_text import html_to_text
from atlas.integrations.mail_types import MailMessage, MailThread, sent_by
from atlas.integrations.public_address import LookUp, PublicOnly, look_up
from atlas.integrations.public_network import PublicTransport

# Loading a picture from the web can tell the sender the email was opened.
_PICTURE = re.compile(r"""(<img\b[^>]*?\bsrc\s*=\s*)(["'])(https?://[^"']+)\2""", re.IGNORECASE)
_INSIDE = re.compile(r"""(\bsrc\s*=\s*)(["']?)cid:([^"'\s>]+)\2""", re.IGNORECASE)
_LINK = re.compile(r"<a\b[^>]*>", re.IGNORECASE)
_TARGET = re.compile(r"""\s(?:target|rel)\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)""", re.IGNORECASE)
_MOST_PICTURES = 40
_MOST_PICTURE_BYTES = 3 * 1024 * 1024
_PREVIEW_CHARS = 160


def picture_transport(
    *, network: httpcore.AsyncNetworkBackend | None = None, look_up: LookUp = look_up
) -> httpx.AsyncBaseTransport:
    """Public addresses only, its socket pinned to the address checked, as every guarded fetch."""
    pinned = PublicTransport(network=network, look_up=look_up, most_bytes=_MOST_PICTURE_BYTES)
    return PublicOnly(pinned, look_up=look_up)


@dataclass(frozen=True)
class Original:
    message: MailMessage
    page: str
    pictures_left_out: int
    has_quoted: bool
    lines: int


@dataclass(frozen=True)
class InThread:
    message_id: str
    sender: str
    date: str
    preview: str
    mine: bool
    draft: bool


def mine(reach: Reach, message: MailMessage) -> bool:
    return sent_by(message.sender, reach.account)


def answered(reach: Reach, thread: MailThread, message_id: str | None) -> MailMessage | None:
    """The message a reply answers: `message_id`, else the newest the user didn't send, else the
    newest they did; never their unsent draft unless it was named or is all there is."""
    named = [m for m in thread.messages if m.message_id == message_id]
    sent = thread.sent()
    theirs = [m for m in sent if not mine(reach, m)]
    return (named or theirs or sent or thread.messages or [None])[-1]


async def thread(reach: Reach, thread_id: str) -> list[InThread]:
    """Each message in the thread, oldest first. Raises ProviderError, or httpx.HTTPError when
    the mail service doesn't answer."""
    found = await mail.read_thread(reach, thread_id)
    return [
        InThread(
            m.message_id, m.sender, m.date, preview(m, _PREVIEW_CHARS), mine(reach, m), m.draft
        )
        for m in found.messages
    ]


async def original(
    reach: Reach,
    thread_id: str,
    message_id: str | None,
    *,
    pictures: bool,
    quoted: bool = False,
) -> Original:
    """The message (by `message_id`, else the one a reply answers) as a page. Raises
    ProviderError, or httpx.HTTPError when the mail service doesn't answer."""
    shown = answered(reach, await mail.read_thread(reach, thread_id), message_id)
    if shown is None:
        raise ProviderError("not_found", "That thread has no messages.")
    if not shown.html:
        words, folded = new_text(shown.text)
        words = shown.text if quoted else words
        return Original(shown, _words_page(words), 0, folded, _lines_of(words))
    body, folded = new_html(shown.html)
    body = _strip_scripts(shown.html if quoted else body)
    body = _opening_outside(await _with_inside(reach, shown, body))
    if pictures:
        body = await _with_pictures(body)
    lines = _lines_of(html_to_text(body))
    return Original(shown, _page(body), len(_PICTURE.findall(body)), folded, lines)


def _lines_of(words: str) -> int:
    return max(1, len(words.splitlines()))


class _ScriptStripper(HTMLParser):
    """Drop `<script>` elements while keeping all other HTML markup intact."""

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

    def handle_comment(self, data: str) -> None:
        if self._skip_depth == 0:
            self._parts.append(f"<!--{data}-->")

    def handle_decl(self, decl: str) -> None:
        if self._skip_depth == 0:
            self._parts.append(f"<!{decl}>")

    def handle_pi(self, data: str) -> None:
        if self._skip_depth == 0:
            self._parts.append(f"<?{data}>")

    def unknown_decl(self, data: str) -> None:
        if self._skip_depth == 0:
            self._parts.append(f"<![{data}]>")


def _strip_scripts(body: str) -> str:
    stripper = _ScriptStripper()
    stripper.feed(body)
    stripper.close()
    return stripper.result()


def _opening_outside(body: str) -> str:
    return _LINK.sub(
        lambda m: (
            f'{_TARGET.sub("", m.group(0))[:-1].rstrip("/ ")} target="_blank" rel="noreferrer">'
        ),
        body,
    )


async def _with_inside(reach: Reach, message: MailMessage, body: str) -> str:
    wanted = {found.group(3).lower() for found in _INSIDE.finditer(body)}
    fetched: dict[str, str] = {}
    for picture in message.inside[:_MOST_PICTURES]:
        key = picture.content_id.lower()
        if key not in wanted or not picture.mime_type.startswith("image/"):
            continue
        content = picture.data
        if not content and picture.attachment_id:
            try:
                content = await mail.attachment(reach, message.message_id, picture.attachment_id)
            except (ProviderError, httpx.HTTPError):
                continue
        if content and len(content) <= _MOST_PICTURE_BYTES:
            fetched[key] = f"data:{picture.mime_type};base64,{base64.b64encode(content).decode()}"
    return _INSIDE.sub(
        lambda m: (
            f'{m.group(1)}"{fetched[m.group(3).lower()]}"'
            if m.group(3).lower() in fetched
            else m.group(0)
        ),
        body,
    )


def _page(body: str) -> str:
    return (
        '<!doctype html><html><head><meta charset="utf-8">'
        "<style>body{margin:16px;font:14px/1.5 -apple-system,Helvetica,Arial,sans-serif;"
        "color:#121117;background:#fff}img{max-width:100%;height:auto}</style>"
        f"</head><body>{body}</body></html>"
    )


def _words_page(text: str) -> str:
    return _page(f'<div style="white-space:pre-wrap">{html.escape(text)}</div>')


async def _with_pictures(page: str) -> str:
    addresses = list(dict.fromkeys(m.group(3) for m in _PICTURE.finditer(page)))[:_MOST_PICTURES]
    fetched: dict[str, str] = {}
    async with httpx.AsyncClient(
        transport=picture_transport(), timeout=8.0, follow_redirects=False
    ) as client:
        for address in addresses:
            try:
                response = await client.get(html.unescape(address))
            except httpx.HTTPError:
                continue
            kind = response.headers.get("content-type", "").split(";")[0].strip()
            if (
                response.status_code != 200
                or not kind.startswith("image/")
                or len(response.content) > _MOST_PICTURE_BYTES
            ):
                continue
            fetched[address] = f"data:{kind};base64,{base64.b64encode(response.content).decode()}"
    return _PICTURE.sub(
        lambda m: (
            f"{m.group(1)}{m.group(2)}{fetched[m.group(3)]}{m.group(2)}"
            if m.group(3) in fetched
            else m.group(0)
        ),
        page,
    )
