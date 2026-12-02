"""Words a user reads never name the server's insides (desktop/AGENTS.md, User-facing words): a key
file or a key's name, a server path, a stack trace, an HTTP code, the model's company. Live
2026-11-07 Settings › Vault said "the server's key file has no Vault key". `check_changes` runs
this on the lines a change adds to where users' words are written; a log line, an admin's cause,
a comment, a docstring and a string that is only a name (a key's own name in code) may name them,
and so may a line marked `allow-word: internals` (a quotation).
"""

from __future__ import annotations

import io
import re
import tokenize
from pathlib import Path

# Where what users read is written; tool descriptions (atlas/tools) are the model's, contracts the
# developer's, and the server's own commands (infra, scripts) the admin's.
USER_FACING = (
    "desktop/src/renderer/",
    "atlas/api/",
    "atlas/store/",
    "atlas/connections/",
    "atlas/approvals/",
)
NOT_USER_FACING = ("atlas/api/contracts/",)
INTERNALS = re.compile(
    r"key file|keys\.env|/etc/atlas|server's key|stack trace|Traceback|status code"
    r"|\bHTTP [1-5]\d\d\b|\b(?:DeepSeek|OpenAI|Moonshot)\b"
    r"|\b[A-Z][A-Z0-9_]*_(?:API_KEY|SECRET|TOKEN|CLIENT_ID|CLIENT_SECRET|KEY)\b"
)
# A line for the log or the admin, or a comment, may name them.
FOR_THE_ADMIN = re.compile(r"\blog(?:ger|ging)?\.|\bcause=|\bprint\(|^\s*(?:#|//|\*|/\*)")
# A quoted name alone ("ATLAS_VAULT_KEY", a placeholder the user types their own name over) is
# code, not words.
QUOTED_NAME = re.compile(r"""(["'`])[A-Za-z_][A-Za-z0-9_.-]*\1""")
ALLOW = "allow-word: internals"
_SKIP = {tokenize.NL, tokenize.COMMENT, tokenize.ENCODING}
_STARTS = {tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT, None}


def problems(root: Path, added: dict[str, list[tuple[int, str]]]) -> list[str]:
    found: list[str] = []
    for path, lines in added.items():
        if not path.startswith(USER_FACING) or path.startswith(NOT_USER_FACING):
            continue
        said = _python_words(root / path) if path.endswith(".py") else None
        for number, text in lines:
            if ALLOW in text or FOR_THE_ADMIN.search(text):
                continue
            words = " ".join(said.get(number, [])) if said is not None else _screen_words(text)
            match = INTERNALS.search(words)
            if match:
                found.append(
                    f'{path}:{number}: a user reads "{match.group(0)}": name what the user can do, '
                    "and keep the server's detail for the log"
                )
    return found


# A screen's strings (the desktop's code writes them in double quotes or backticks) and its JSX
# text, between a tag's end and the next tag.
_SCREEN_STRING = re.compile(r""""(?:[^"\\]|\\.)*"|`(?:[^`\\]|\\.)*`""")
_JSX_TEXT = re.compile(r">([^<>{}]+)<")


def _screen_words(line: str) -> str:
    """A line of the desktop's screens as the user may read it: its strings and JSX text, but a
    quoted name alone; never its code."""
    strings = [
        s.group(0) for s in _SCREEN_STRING.finditer(line) if not QUOTED_NAME.fullmatch(s.group(0))
    ]
    return " ".join([*strings, *(t.group(1) for t in _JSX_TEXT.finditer(line))])


def _python_words(file: Path) -> dict[int, list[str]]:
    """Each line's words in the file's strings, but docstrings and strings that are only a name."""
    try:
        tokens = [
            token
            for token in tokenize.generate_tokens(io.StringIO(file.read_text()).readline)
            if token.type not in _SKIP
        ]
    except (OSError, SyntaxError, tokenize.TokenError):
        return {}
    words: dict[int, list[str]] = {}
    for index, token in enumerate(tokens):
        if token.type not in {tokenize.STRING, _FSTRING_MIDDLE}:
            continue
        before = tokens[index - 1].type if index else None
        after = tokens[index + 1].type if index + 1 < len(tokens) else None
        if token.type == tokenize.STRING and before in _STARTS and after == tokenize.NEWLINE:
            continue  # a docstring
        if QUOTED_NAME.fullmatch(token.string.lstrip("rbfuRBFU")):
            continue
        for number in range(token.start[0], token.end[0] + 1):
            words.setdefault(number, []).append(token.string)
    return words


_FSTRING_MIDDLE = getattr(tokenize, "FSTRING_MIDDLE", -1)
