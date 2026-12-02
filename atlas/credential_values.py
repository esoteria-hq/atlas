"""Process-private matching of configured credentials and values observed by trusted transports."""

import base64
import json
import re
import threading
from collections import OrderedDict
from typing import Any
from urllib.parse import quote, quote_plus

_recent: OrderedDict[str, None] = OrderedDict()
_lock = threading.RLock()
_generation = 0
_compiled: tuple[int, re.Pattern[str] | None] = (-1, None)
MAX_VALUES = 8192
_BASE64 = re.compile(r"(?<![A-Za-z0-9+/_-])[A-Za-z0-9+/_-]{12,}={0,2}(?![A-Za-z0-9=+/_-])")


def remember(value: str | None) -> None:
    """Remember reusable values of at least eight characters; never return or log their text."""
    global _generation
    if not value or len(value) < 8:
        return
    with _lock:
        if value in _recent:
            _recent.move_to_end(value)
            return
        _recent[value] = None
        if len(_recent) > MAX_VALUES:
            _recent.popitem(last=False)
        _generation += 1


def generation() -> int:
    """The opaque revision of trusted credential values, for dependent redaction caches."""
    with _lock:
        return _generation


def contains(text: str, *, values: tuple[str, ...] = ()) -> bool:
    """Match known credentials, including explicit values below the global retention threshold."""
    matcher = _matcher()
    if values:
        forms = {form for value in values if value for form in _forms(value)}
        patterns = [re.escape(form) for form in sorted(forms, key=len, reverse=True)]
        if matcher is not None:
            patterns.append(matcher.pattern)
        matcher = re.compile("|".join(patterns)) if patterns else None
    return bool(
        matcher
        and (
            matcher.search(text)
            or any(_encoded(match, matcher) for match in _BASE64.finditer(text))
        )
    )


def redact_values(text: str) -> str:
    """Mask known values without changing the trusted request that actually authenticates."""
    matcher = _matcher()
    if matcher is None:
        return text
    scrubbed = _BASE64.sub(
        lambda match: "[REDACTED]" if _encoded(match, matcher) else match[0], text
    )
    return matcher.sub("[REDACTED]", scrubbed)


def _encoded(match: re.Match[str], matcher: re.Pattern[str]) -> bool:
    """Recognize a known secret inside a reusable Basic value, including an unlabeled echo.

    Matching the whole encoded word prevents leaving recoverable fragments around a mask.
    There is no recursive decoding or claim about arbitrary program transformations.
    """
    word = match[0]
    try:
        decoded = base64.b64decode(word + "=" * (-len(word) % 4), altchars=b"-_", validate=True)
    except ValueError:
        return False
    return matcher.search(decoded.decode("utf-8", errors="replace")) is not None


def redact_json(text: str) -> str:
    """Preserve ordinary argument bytes; decode and scrub credential-bearing JSON for history."""
    try:
        value: object = json.loads(text)
        canonical = json.dumps(value, ensure_ascii=False)
    except (ValueError, RecursionError):
        return redact_values(text)
    return redact_values(canonical) if contains(canonical) else text


def _matcher() -> re.Pattern[str] | None:
    global _compiled
    with _lock:
        if _compiled[0] != _generation:
            forms = {form for value in _recent for form in _forms(value)}
            _compiled = (_generation, _compile(forms) if forms else None)
        return _compiled[1]


def _compile(forms: set[str]) -> re.Pattern[str]:
    try:
        return re.compile(_trie(forms))
    except RecursionError:
        # Values nested as prefixes of each other thousands deep: the flat, slower alternation.
        return re.compile("|".join(re.escape(f) for f in sorted(forms, key=len, reverse=True)))


def _trie(forms: set[str]) -> str:
    """One pattern matching the longest of `forms` at each position, shaped as a trie: `re`
    tries every alternative of a flat alternation at every position, which cost as much per
    character as values are remembered."""
    root: dict[str | None, Any] = {}
    for form in forms:
        node = root
        for char in form:
            node = node.setdefault(char, {})
        node[None] = {}
    return _branches(root)


def _branches(node: dict[str | None, Any]) -> str:
    """The pattern under `node`: a run of single-child steps is one literal, so recursion goes
    only as deep as the branchings, and a form ending here is the shorter, later choice."""
    choices: list[str] = []
    for char, child in sorted((c, n) for c, n in node.items() if c is not None):
        literal = char
        while len(child) == 1 and None not in child:
            ((step, child),) = child.items()
            literal += step
        choices.append(re.escape(literal) + _branches(child))
    if not choices:
        return ""
    body = choices[0] if len(choices) == 1 else "(?:" + "|".join(choices) + ")"
    return f"(?:{body})?" if None in node else body


def _forms(value: str) -> set[str]:
    raw = value.encode()
    return {
        value,
        quote(value, safe=""),
        quote_plus(value, safe=""),
        raw.hex(),
        raw.hex().upper(),
        base64.b64encode(raw).decode(),
        base64.urlsafe_b64encode(raw).decode(),
        json.dumps(value)[1:-1],
        json.dumps(value, ensure_ascii=False)[1:-1],
    }
