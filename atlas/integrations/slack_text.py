"""Slack's message text and times made readable: member and channel codes become names, links
keep their text and address, `ts` becomes a time; the user's own words made Slack's markup again
(`written`); whether a message Slack gives back says what was posted (`same_words`); and what a
readable message says of its own, without what it quotes (`unquoted`).

Slack writes a mention as `<@U123>`, a channel as `<#C123|name>`, a link as `<https://…|text>`,
`@here` and the like as `<!here>`, and escapes `&`, `<` and `>` everywhere else.
"""

import re
from collections.abc import Mapping
from datetime import UTC, datetime

# One piece of Slack's markup: what it points at, then optionally `|` and its words.
_TOKEN = re.compile(r"<([^<>|]*)(?:\|([^<>]*))?>")
# What a link points at starts with its scheme: `https:`, `mailto:`.
_SCHEME = re.compile(r"[a-z][a-z0-9+.-]*:", re.IGNORECASE)


def moment(ts: str) -> datetime:
    """The time of a Slack `ts` ("epoch.micro"), in UTC."""
    return datetime.fromtimestamp(float(ts), UTC)


def mentioned(text: str) -> tuple[list[str], list[str]]:
    """The member ids `text` mentions, and the ids of the channels it mentions without a name."""
    people: list[str] = []
    channels: list[str] = []
    for token in _TOKEN.finditer(text):
        target, label = token.group(1), token.group(2)
        if target.startswith("@"):
            people.append(target[1:])
        elif target.startswith("#") and not label:
            channels.append(target[1:])
    return people, channels


def readable(text: str, people: Mapping[str, str], channels: Mapping[str, str]) -> str:
    """`text` as the user reads it in Slack: `@Real Name` for a mention (from `people`, by member
    id), `#name` for a channel (from `channels` when the markup gives no name), `@here`, a link's
    words with its address, and Slack's escapes undone."""
    shown: list[str] = []
    end = 0
    for token in _TOKEN.finditer(text):
        shown += [_unescaped(text[end : token.start()]), _shown(token, people, channels)]
        end = token.end()
    return "".join([*shown, _unescaped(text[end:])])


def unquoted(text: str) -> str:
    """`text`, as `readable` gives it, without what Slack shows as a quote: a line starting with
    `>`, and everything from a `>>>` on."""
    kept: list[str] = []
    for line in text.splitlines():
        start = line.lstrip()
        if start.startswith(">>>"):
            break
        if not start.startswith(">"):
            kept.append(line)
    return "\n".join(kept)


def written(words: str, markup: str, people: Mapping[str, str], channels: Mapping[str, str]) -> str:
    """The user's `words`, edited from how `markup` reads (`readable`), as Slack's markup again:
    each piece of `markup` whose words they kept (`@Priya Rao`, `#acme-deal`, `@here`, a link)
    is that piece again, and everything else is their own text, escaped, so a name they typed
    is plain text and notifies nobody."""
    kept = {
        _escaped(_shown(token, people, channels)): token.group(0)
        for token in _TOKEN.finditer(markup)
    }
    if not kept:
        return _escaped(words)
    # The longest first, so @Priya Rao is kept whole before @Priya; never inside a longer word.
    pieces = sorted(kept, key=len, reverse=True)
    pattern = "|".join(
        re.escape(piece) + (r"(?!\w)" if piece[-1:].isalnum() else "") for piece in pieces
    )
    return re.sub(pattern, lambda found: kept[found.group(0)], _escaped(words))


def same_words(posted: str, given: str) -> bool:
    """Whether `given`, a message's text as Slack gives it back, says what `posted` (Slack's
    markup, as it was posted) said. Slack keeps a message's text as posted but for its own
    markup: it escapes a bare `&`, `<` or `>`, links a bare address (`<https://…>`, an email as
    `<mailto:…|…>`), and may add a channel's or person's name to its mention; so mentions,
    channels and @here compare by what they point at, a link by its words (its address when it
    has none), and the rest with Slack's escapes undone and spaces evened out."""
    return _compared(posted) == _compared(given)


def _compared(text: str) -> str:
    pieces: list[str] = []
    end = 0
    for token in _TOKEN.finditer(text):
        target, label = token.group(1), token.group(2)
        if target[:1] in ("@", "#", "!"):
            piece = f"<{target}>"
        elif _SCHEME.match(target):
            piece = _unescaped(label or target.removeprefix("mailto:"))
        else:
            # Not Slack's markup: angle brackets the text holds.
            piece = _unescaped(token.group(0))
        pieces += [_unescaped(text[end : token.start()]), piece]
        end = token.end()
    return " ".join("".join([*pieces, _unescaped(text[end:])]).split())


def _shown(token: re.Match[str], people: Mapping[str, str], channels: Mapping[str, str]) -> str:
    target, label = token.group(1), _unescaped(token.group(2) or "")
    if target.startswith("@"):
        return f"@{people.get(target[1:]) or label or target[1:]}"
    if target.startswith("#"):
        return f"#{label or channels.get(target[1:]) or target[1:]}"
    if target.startswith("!"):
        # @here, @channel, @everyone, a user group (`!subteam^S…`) or a date (`!date^…`).
        word = target[1:].split("^")[0]
        if word in ("here", "channel", "everyone"):
            return f"@{word}"
        return label or f"@{word}"
    address = _unescaped(target).removeprefix("mailto:")
    return f"{label} ({address})" if label and label != address else address


def _unescaped(text: str) -> str:
    return text.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")


def _escaped(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
