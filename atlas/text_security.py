"""Scrub credentials and recognizable token shapes from model-bound text and diagnostics."""

import json
import math
import re
import threading
from collections import OrderedDict
from typing import cast

from atlas.credential_shapes import CREDENTIAL_PATTERN
from atlas.credential_values import generation, redact_values
from atlas.pci_scrub import redact_pattern_through_invisible, scrub_pci

# The keys a credential is written under: in a header or a form, and in the config files CLI
# logins keep (gh's hosts.yml `oauth_token`, npm's .npmrc `_authToken`).
_KEYS = (
    r"password|passwd|api[_-]?key|private[_-]?key|access[_-]?token|oauth[_-]?token"
    r"|refresh[_-]?token|_?auth[_-]?token|secret|authorization"
)
# A key word anywhere in an underscore- or dash-joined name: `DB_PASSWORD`, `client_secret`.
_NAMED = rf"(?:[A-Za-z0-9]+[_-])*(?:{_KEYS})(?:[_-][A-Za-z0-9]+)*"
_PATTERNS = (
    re.compile(
        r"(?i)(\b(?:Proxy-)?Authorization[\"']?\s*[:=]\s*[\"']?Basic\s+)([A-Za-z0-9+/=_-]+)"
    ),
    re.compile(r"(?i)(\bBearer\s+)([A-Za-z0-9._~+/=-]+)"),
    re.compile(rf"(?i)((?<![A-Za-z0-9_-]){_NAMED}[\"']?\s*[:=]\s*[\"']?)([^\s\"',;]+)"),
    re.compile(r"(://[^/\s:@]+:)([^@\s/]+)(?=@)"),
)
_CREDENTIAL_FIELD = re.compile(rf"(?i)(?:{_NAMED}|(?:proxy[-_])?authorization)")
# What stands where a credential's value would but only names the variable holding it: `$NAME`,
# `${NAME}` or `${NAME:-…}`, `%NAME%`, `$env:NAME`, or a bare environment-style name
# (`VERIFY_TEST_TOKEN`). A name is no credential, so it stays.
_VARIABLE = re.compile(
    r"\$[A-Za-z_][A-Za-z0-9_]*|\$\{[A-Za-z_][A-Za-z0-9_]*(?:[:?+=-][^}]*)?\}"
    r"|%[A-Za-z_][A-Za-z0-9_]*%|\$env:[A-Za-z_][A-Za-z0-9_]*|[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+"
)

# Each text's last scrubbing, by the credential values' generation, up to this many characters:
# the texts a run sends, and each string and key inside them, which the next run sends again.
_redacted: OrderedDict[tuple[int, bool, str], str] = OrderedDict()
_lock = threading.Lock()
_KEPT_CHARS = 8_000_000
_kept_chars = 0


def redact(text: str) -> str:
    """Scrub JSON as values, preserving escaped line breaks and neighboring business facts."""
    return _kept(text, as_json=True)


# Logs only, as text the model reads may name a token or a code that is no credential (a sign-up
# link's, a coin's, an invite's): a bare `token` key, which client.json keeps the engine's under,
# and a sign-in's one-time code in an address's query, as an OAuth return carries it.
_LOG_ONLY = (
    re.compile(r"(?i)((?<![A-Za-z0-9_-])token[\"']?\s*[:=]\s*[\"']?)([^\s\"',;&#]+)"),
    re.compile(r"(?i)([?&]code=)([^\s&#\"']+)"),
)


def redact_log(text: str) -> str:
    """What `redact` leaves, without a bare `token` key's value or a `code=` in an address's
    query."""
    text = redact(text)
    for pattern in _LOG_ONLY:
        text = pattern.sub(_masked, text)
    return text


def _kept(text: str, *, as_json: bool) -> str:
    key = (generation(), as_json, text)
    with _lock:
        if (kept := _redacted.get(key)) is not None:
            _redacted.move_to_end(key)
            return kept
    scrubbed = _redact(text) if as_json else _plain(text)
    global _kept_chars
    with _lock:
        if key not in _redacted and len(text) <= _KEPT_CHARS:
            _redacted[key] = scrubbed
            _kept_chars += len(text)
            while _kept_chars > _KEPT_CHARS:
                (_, _, old), _ = _redacted.popitem(last=False)
                _kept_chars -= len(old)
    return scrubbed


# A run of key characters long enough to be a key (a slash splits a path or a URL into its parts).
_TOKEN = re.compile(r"(?<![A-Za-z0-9_+=-])[A-Za-z0-9_+=-]{20,}(?![A-Za-z0-9_+=-])")


def redact_screen(text: str) -> str:
    """What `redact` leaves, without any token shaped like a key: text read off the user's
    screen (a Glance) holds keys of every vendor, under labels no pattern knows ("API Key", "Exa"),
    and a key's value never matters to what Atlas learns. A word, a slug or a short id stays."""
    return _TOKEN.sub(
        lambda match: "[REDACTED]" if _key_shaped(match[0]) else match[0], redact(text)
    )


def _key_shaped(token: str) -> bool:
    if not (any(char.isdigit() for char in token) and any(char.isalpha() for char in token)):
        return False
    parts = [part for part in re.split(r"[-_]", token) if part]
    # A long random part is a key whatever words come before it (Linear's `lin_api_…`).
    if any(len(part) >= 16 and _random(part) for part in parts):
        return True
    # A slug (how-to-run-a-sales-call-in-2026) is mostly words.
    if len(parts) >= 3 and sum(part.isalpha() for part in parts) * 2 >= len(parts):
        return False
    return _bits_per_char(token) >= 3.0


def _random(part: str) -> bool:
    mixed = any(char.isdigit() for char in part) and any(char.isalpha() for char in part)
    return mixed and _bits_per_char(part) >= 3.0


def _bits_per_char(token: str) -> float:
    counts = {char: token.count(char) for char in set(token)}
    return -sum(n / len(token) * math.log2(n / len(token)) for n in counts.values())


def _redact(text: str) -> str:
    if text.lstrip().startswith(("{", "[", '"')):
        try:
            original: object = json.loads(text)
            scrubbed = _structured(original)
            if scrubbed != original:
                return json.dumps(scrubbed, ensure_ascii=False)
            return text
        except (ValueError, RecursionError):
            pass
    return _plain(text)


def _structured(value: object) -> object:
    if isinstance(value, str):
        return _kept(value, as_json=True)
    if isinstance(value, list):
        return [_structured(part) for part in cast(list[object], value)]
    if isinstance(value, dict):
        return {
            _kept(key, as_json=False): (
                "[REDACTED]"
                if _CREDENTIAL_FIELD.fullmatch(key)
                and part not in (None, "", False)
                and not (isinstance(part, str) and _VARIABLE.fullmatch(part))
                else _structured(part)
            )
            for key, part in cast(dict[str, object], value).items()
        }
    if (
        isinstance(value, int | float)
        and not isinstance(value, bool)
        and redact_values(str(value)) != str(value)
    ):
        return "[REDACTED]"
    return value


def _plain(text: str) -> str:
    text = redact_pattern_through_invisible(redact_values(text), CREDENTIAL_PATTERN, "[REDACTED]")
    text = scrub_pci(text, "[REDACTED]")
    for pattern in _PATTERNS:
        text = pattern.sub(_masked, text)
    return text


def _masked(match: re.Match[str]) -> str:
    return match[0] if _VARIABLE.fullmatch(match[2]) else match[1] + "[REDACTED]"
