"""A reply card's thread, read from the rep's mailbox: each message's sender, date and opening
words, and any one whole as its sender made it, a page of its own HTML (or of its words, when it
had none) with the earlier mail it quotes folded away until the rep asks.

The pictures it carries inside itself (its signature's logo, `cid:`) are in the page from the
start: they come with the email and tell nobody it was read. Its pictures from the web are left
out until the rep asks, as a mail app does, since loading one can tell the sender it was opened;
asked, the engine fetches each from a public https address (`PublicOnly`: never one inside the
server's network) and puts it in the page as data, so the app still loads nothing from the web.
Its links open in the rep's browser."""

import base64
import html
import re
from dataclasses import dataclass

import httpx

from atlas.connections import mail
from atlas.connections.reach import Reach
from atlas.integrations.errors import ProviderError
from atlas.integrations.mail_quoted import new_html, new_text, preview
from atlas.integrations.mail_text import html_to_text
from atlas.integrations.mail_types import MailMessage, MailThread, sent_by
from atlas.integrations.public_address import PublicOnly

# A picture's address in the email's HTML: <img src="https://…">.
_PICTURE = re.compile(r"""(<img\b[^>]*?\bsrc\s*=\s*)(["'])(https?://[^"']+)\2""", re.IGNORECASE)
# A script in an email: never run, as no mail app runs one.
_SCRIPT = re.compile(r"<script\b.*?</script\s*>", re.IGNORECASE | re.DOTALL)
# A picture from inside the email: src="cid:…".
_INSIDE = re.compile(r"""(\bsrc\s*=\s*)(["']?)cid:([^"'\s>]+)\2""", re.IGNORECASE)
# A link's opening tag, and a target it already names.
_LINK = re.compile(r"<a\b[^>]*>", re.IGNORECASE)
_TARGET = re.compile(r"""\s(?:target|rel)\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)""", re.IGNORECASE)
# At most this many pictures, each at most this big, are fetched or put in for one email.
_MOST_PICTURES = 40
_MOST_PICTURE_BYTES = 3 * 1024 * 1024
# How much of a message the thread shows before the rep opens it.
_PREVIEW_CHARS = 160


def picture_transport() -> httpx.AsyncBaseTransport:
    """How pictures are fetched: public https hosts only. A test stands in its own."""
    return PublicOnly(httpx.AsyncHTTPTransport())


@dataclass(frozen=True)
class Original:
    message: MailMessage
    page: str
    pictures_left_out: int
    # Whether earlier mail it quotes was folded away (shown with `quoted`).
    has_quoted: bool
    # About how many lines of words it shows, for its frame's first height.
    lines: int


@dataclass(frozen=True)
class InThread:
    """One message of a thread as the thread lists it."""

    message_id: str
    sender: str
    date: str
    preview: str
    # Sent by the rep, from the account the card goes from.
    mine: bool
    # The user's unsent draft: nobody has received it.
    draft: bool


def mine(reach: Reach, message: MailMessage) -> bool:
    """Whether the rep sent it: its sender's address is the account's own (jordan@acme.com is
    not dan@acme.com)."""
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
    body = _SCRIPT.sub("", shown.html if quoted else body)
    body = _opening_outside(await _with_inside(reach, shown, body))
    if pictures:
        body = await _with_pictures(body)
    lines = _lines_of(html_to_text(body))
    return Original(shown, _page(body), len(_PICTURE.findall(body)), folded, lines)


def _lines_of(words: str) -> int:
    return max(1, len(words.splitlines()))


def _opening_outside(body: str) -> str:
    """`body` with each link opening in a new window, which Atlas hands to the rep's browser."""
    return _LINK.sub(
        lambda m: (
            f'{_TARGET.sub("", m.group(0))[:-1].rstrip("/ ")} target="_blank" rel="noreferrer">'
        ),
        body,
    )


async def _with_inside(reach: Reach, message: MailMessage, body: str) -> str:
    """`body` with each picture the email carries inside itself put in as data; one that can't
    be read stays a gap."""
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
    """`page` with each picture it loads from a public https address in it as data; one that
    can't be fetched stays out."""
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
