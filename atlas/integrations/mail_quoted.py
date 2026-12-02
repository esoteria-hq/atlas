"""What a message in a thread newly says, apart from the earlier mail it quotes under it ("On Mon,
Priya wrote: > …"); what its sender wrote themselves, apart from what it forwards too; and its
opening words as a clean line.

Mail apps mark the quote each their own way: Gmail a `gmail_quote` block, Outlook a `divRplyFwdMsg`
block or a "From: … Sent: …" header under a rule, Apple Mail and Thunderbird `<blockquote
type="cite">`, Yahoo `yahoo_quoted`, plain text an "On … wrote:" line, "-----Original Message-----"
or `>` lines. A forward is not a quote: what it carries is the message. When cutting at a mark
would leave no words, the message is all quote (a bare forward), and nothing is cut."""

import re

from atlas.integrations.mail_text import html_to_text
from atlas.integrations.mail_types import MailMessage

# Where a quote starts in an email's HTML, earliest wins.
_HTML_MARKS = [
    re.compile(r"""<(?:div|blockquote)\b[^>]*\bclass\s*=\s*["'][^"']*\bgmail_quote\b""", re.I),
    re.compile(r"""<div\b[^>]*\bid\s*=\s*["']?(?:divRplyFwdMsg|appendonsend)\b""", re.I),
    re.compile(r"""<div\b[^>]*\bclass\s*=\s*["'][^"']*\byahoo_quoted\b""", re.I),
    # Outlook desktop: a top rule, then "From:" in bold.
    re.compile(
        r"""<div\b[^>]*border-top:\s*solid[^>]*>\s*<p\b[^>]*>\s*<b>\s*(?:<span[^>]*>\s*)?From:""",
        re.I,
    ),
    re.compile(r"""<hr\b[^>]*>\s*(?:<[^>]+>\s*)*<b>\s*(?:<span[^>]*>\s*)?From:""", re.I),
]
# Apple Mail and Thunderbird: the quote, with its "On …, X wrote:" line just before it.
_CITE = re.compile(r"""<blockquote\b[^>]*\btype\s*=\s*["']?cite""", re.I)
_ATTRIBUTION = re.compile(
    r"(?:<div\b[^>]*>|<p\b[^>]*>|<br\s*/?>)?[^<>]{0,40}\bOn\b[^<>]{3,300}wrote:", re.I
)
_FORWARD = re.compile(r"-{3,}\s*Forwarded message\s*-{3,}|Begin forwarded message:", re.I)

# Where a quote starts in plain text: its line.
_TEXT_MARKS = [
    re.compile(r"^On\b.{3,300}\bwrote:\s*$", re.I | re.S),
    re.compile(r"^-{2,}\s*Original Message\s*-{2,}", re.I),
    re.compile(r"^_{10,}\s*$"),
]
_FROM_HEADER = re.compile(r"^\*?From:\*?\s", re.I)
_SENT_HEADER = re.compile(r"^\*?(?:Sent|Date):\*?\s", re.I)

# What a mail app hides in an email's opening (a preheader's padding) and addresses of any kind.
_INVISIBLE = re.compile("[­͏؜ᅟᅠ឴឵᠎​-‏⁠-⁤﻿]")
_ADDRESS = re.compile(r"[(<\[]?\s*(?:https?://|mailto:|www\.)[^\s)>\]]*\s*[)>\]]?", re.I)
# A plain-text email's *bold*, as Gmail writes it.
_STARRED = re.compile(r"(?<![*\w])\*(?=[^\s*])([^*\n]+?)(?<=[^\s*])\*(?![*\w])")
_EMPTY_BRACKETS = re.compile(r"\(\s*\)|\[\s*\]|<\s*>")
# What a preview leaves out: a signature under its "-- " line, a phone's sign-off, and a mailing
# tool's line about seeing the email elsewhere.
_SIGNATURE = re.compile(r"\n-- ?\n.*$", re.S)
_SENT_FROM = re.compile(r"^\s*(?:Sent from my \w+|Get Outlook for \w+)\s*$", re.I | re.M)
_ELSEWHERE = re.compile(
    r"(?:Having trouble viewing this e-?mail\?\s*)?"
    r"\bView (?:this e-?mail |it )?(?:in (?:your |a )?browser|online|as a web ?page)\.?",
    re.I,
)


def new_html(html: str) -> tuple[str, bool]:
    """`html` up to the earlier mail it quotes, and whether there was any."""
    starts = [m.start() for mark in _HTML_MARKS if (m := mark.search(html))]
    if cite := _CITE.search(html):
        said = [m for m in _ATTRIBUTION.finditer(html, 0, cite.start())]
        near = said and cite.start() - said[-1].end() < 400
        starts.append(said[-1].start() if near else cite.start())
    if not starts:
        return html, False
    cut = min(starts)
    if _FORWARD.search(html, cut, cut + 600) or not html_to_text(html[:cut]).strip():
        return html, False
    return html[:cut], True


def new_text(text: str) -> tuple[str, bool]:
    """`text` up to the earlier mail it quotes, and whether there was any."""
    lines = text.splitlines()
    for at in range(len(lines)):
        if not _quote_starts(lines, at):
            continue
        before = "\n".join(lines[:at]).strip()
        # A forward's own header ("From: … Date: …") under its marker is the message, not a quote.
        if not before or _FORWARD.search("\n".join(lines[: at + 3])):
            return text, False
        return before, True
    return text, False


def _quote_starts(lines: list[str], at: int) -> bool:
    line = lines[at].strip()
    if any(mark.match(line) for mark in _TEXT_MARKS):
        return True
    # Gmail wraps a long "On …, X wrote:" over two lines.
    wrapped = f"{line} {lines[at + 1].strip()}" if at + 1 < len(lines) else ""
    if line.lower().startswith("on ") and _TEXT_MARKS[0].match(wrapped):
        return True
    if _FROM_HEADER.match(line):
        return any(_SENT_HEADER.match(later.strip()) for later in lines[at + 1 : at + 5])
    # From here on, only `>` lines.
    return line.startswith(">") and all(
        not later.strip() or later.lstrip().startswith(">") for later in lines[at:]
    )


def words_of(message: MailMessage) -> str:
    """What the message newly says, as words: from its HTML when it has one (a promotion's plain
    copy is mostly tracking addresses), else its text."""
    if message.html:
        return html_to_text(new_html(message.html)[0])
    return new_text(message.text)[0]


def preview(message: MailMessage, chars: int) -> str:
    """The message's opening words on one line, at most `chars` long: not the mail it quotes, its
    signature, addresses, its "view in browser" line or anything a mail app hides."""
    words = _INVISIBLE.sub("", words_of(message)).replace(" ", " ")
    words = _SENT_FROM.sub("", _SIGNATURE.sub("", words.replace("\r", "")))
    words = _EMPTY_BRACKETS.sub(" ", _ADDRESS.sub(" ", _ELSEWHERE.sub(" ", words)))
    words = _STARRED.sub(r"\1", words)
    line = " ".join(words.split())
    return line if len(line) <= chars else f"{line[: chars - 1].rstrip()}…"


def own_words(message: MailMessage) -> str:
    """What the message's sender wrote in it themselves: its new words (`words_of`) up to anything
    it forwards, its `>` lines left out. A bare forward has none of its own."""
    words = words_of(message)
    if forward := _FORWARD.search(words):
        words = words[: forward.start()]
    return "\n".join(line for line in words.splitlines() if not line.lstrip().startswith(">"))
