"""A lint suppression names what it silences and says why on its own line: `# noqa: CODE - why`,
`# pyright: ignore[rule] - why`, and the desktop's `// eslint-disable-next-line rule -- why`
(ESLint reads what follows ` -- ` as the reason), the why a few words long. A bare one silences
every rule and one without a reason leaves its reviewer to guess, so `check_changes` fails an
added line carrying either, and a `# type: ignore`, which pyright here doesn't read
(`enableTypeIgnoreComments`). A comment that turns a check down for a whole file needs a reason
too: ESLint's (`/* eslint no-console: "off" -- why */`) takes one, and pyright's
(`# pyright: basic`, `# pyright: reportX=false`) can't carry one, so it is refused in favour of
suppressing the lines that need it. Ruff (PGH003, PGH004, RUF100) and pyright
(`reportUnnecessaryTypeIgnoreComment`) refuse blanket and unneeded ones across the tree; ESLint's
`ban-ts-comment` covers `@ts-expect-error`. Files ruff skips (`extend-exclude` in pyproject.toml:
notes, fixtures, skills kept byte for byte) are not read. The desktop's `page-effects/` rules are
never turned off, reason or not (_NEVER_OFF): a page's effect goes in a shared hook instead.
"""

from __future__ import annotations

import fnmatch
import io
import re
import tokenize
import tomllib
from pathlib import Path

PYTHON = (".py", ".pyi")
SCRIPT = (".ts", ".tsx", ".mjs", ".js", ".cjs", ".jsx")
# One suppression and the codes it names. A line may carry several (ruff's and pyright's), each
# with its own reason before the next one.
_PRAGMA = re.compile(
    r"#\s*(?:(?P<noqa>(?:(?:ruff|flake8):\s*)?noqa)"
    r"(?::\s*(?P<noqa_codes>[A-Z]+\d+(?:[,\s]+[A-Z]+\d+)*))?"
    r"|(?P<typed>(?:type|pyright):\s*ignore)(?:\[(?P<typed_codes>[^\]]*\w[^\]]*)\])?)",
    re.IGNORECASE,
)
# Pyright's file-wide comment, its operands comma-separated: a lower mode than the project's
# strict, or a rule turned off or down to a warning.
_PYRIGHT_FILE = re.compile(r"#\s*pyright:\s*(?!ignore\b)(?P<operands>[^#]*)", re.IGNORECASE)
_WEAKER = re.compile(r"basic|standard|report\w+\s*=\s*(?:false|none|information|warning)")
_ESLINT = re.compile(
    r"(?://|/\*)\s*(?P<directive>eslint-disable(?:-next-line|-line)?)(?![\w-])(?P<rest>.*)"
)
# ESLint's inline config (`/* eslint rule: "off" */`) turning a rule off or down to a warning.
_ESLINT_CONFIG = re.compile(r"/\*\s*(?P<directive>eslint)\s(?P<rest>.*)")
_TURNED_DOWN = re.compile(r""":\s*\[?\s*(?:["']?(?:off|warn)["']?|[01])\s*[,\]*]""")
# A reason is a few words, not a token that only looks like one.
_WORDS = 3
_WORD = re.compile(r"[A-Za-z][A-Za-z'’-]*")
_NOQA = '"# noqa: E402 - browser_use reads the switches set above on import"'
_PYRIGHT = '"# pyright: ignore[reportPrivateUsage] - the test reads the state it built"'
_ESLINT_FORM = '"// eslint-disable-next-line no-console -- the CLI\'s only output"'
_ESLINT_CONFIG_FORM = '"/* eslint no-console: \\"off\\" -- the CLI\'s only output */"'
# Rules no line or file turns off, whatever its reason: a page effect suppressed is a new one.
_NEVER_OFF = re.compile(r"(?<![\w/-])page-effects/[\w-]+")


def problems(root: Path, added: dict[str, list[tuple[int, str]]]) -> list[str]:
    found: list[str] = []
    skipped = ruff_skips(root)
    for path, lines in added.items():
        if ruff_skipped(path, skipped):
            continue
        if path.endswith(PYTHON) or python_script(root / path):
            comments = python_comments(root / path)
            for number, _ in lines:
                found += [f"{path}:{number}: {said}" for said in _python(comments.get(number, ""))]
        elif path.endswith(SCRIPT):
            for number, text in lines:
                found += [f"{path}:{number}: {said}" for said in _script(text)]
    return found


def _python(comment: str) -> list[str]:
    said: list[str] = []
    for pragma in _PRAGMA.finditer(comment):
        written, form = pragma.group(0), _NOQA if pragma.group("noqa") else _PYRIGHT
        if pragma.group("typed") and pragma.group("typed").lower().startswith("type"):
            said.append(
                f'pyright here doesn\'t read "{written}": write "# pyright: ignore[<its rule>] - '
                f'<why>" instead, as {_PYRIGHT}'
            )
        elif not (pragma.group("noqa_codes") or pragma.group("typed_codes")):
            said.append(
                f'a bare "{written}" silences every rule: name the one it silences and why, as '
                f"{form}"
            )
        elif not _reasoned(comment[pragma.end() :].split("#")[0], " - "):
            said.append(
                f'"{written}" says no reason: add " - <why, in a few words>" after its rule, as '
                f"{form}"
            )
    file_wide = _PYRIGHT_FILE.search(comment)
    if file_wide and any(
        _WEAKER.fullmatch(operand.strip()) for operand in file_wide.group("operands").split(",")
    ):
        said.append(
            f'"{file_wide.group(0).strip()}" weakens pyright for the whole file, with no room for '
            f"a reason: suppress only the lines that need it, as {_PYRIGHT}"
        )
    return said


def _script(line: str) -> list[str]:
    directive = _ESLINT.search(line) or _ESLINT_CONFIG.search(line)
    never = directive and _NEVER_OFF.search(directive.group("rest").partition(" -- ")[0])
    if never:
        return [
            f'"{never.group(0)}" is never turned off: put the effect in a shared hook in '
            "src/renderer/lib/ named for the one outside thing it follows, its callback written "
            "in place (as useNow follows the clock), and call that hook from the page"
        ]
    found = _ESLINT.search(line)
    if found:
        rules, _, why = found.group("rest").removesuffix("*/").partition(" -- ")
        if rules.strip() and _reasoned(f" -- {why}", " -- "):
            return []
        return [
            f'"{found.group("directive")}" needs its rule and, after " -- ", why in a few words, '
            f"as {_ESLINT_FORM}"
        ]
    config = _ESLINT_CONFIG.search(line)
    if config:
        rules, _, why = config.group("rest").partition(" -- ")
        if _TURNED_DOWN.search(rules + ",") and not _reasoned(f" -- {why}", " -- "):
            return [
                f'"/* eslint ... */" turns a rule down for the whole file: say why in a few words '
                f'after " -- ", as {_ESLINT_CONFIG_FORM}'
            ]
    return []


def _reasoned(after: str, separator: str) -> bool:
    """`after` (what follows a suppression's rules) opens with `separator`, then a few words."""
    if not after.startswith(separator):
        return False
    return len(_WORD.findall(after.removesuffix("*/"))) >= _WORDS


def ruff_skips(root: Path) -> list[str]:
    try:
        settings = tomllib.loads((root / "pyproject.toml").read_text())
    except (OSError, tomllib.TOMLDecodeError):
        return []
    return list(settings.get("tool", {}).get("ruff", {}).get("extend-exclude", []))


def ruff_skipped(path: str, patterns: list[str]) -> bool:
    """Whether ruff's `extend-exclude` skips `path`: a pattern without a slash names a file or
    folder anywhere; one with a slash, a path from the root (`**/` matching no folder too)."""
    parts = path.split("/")
    prefixes = ["/".join(parts[: count + 1]) for count in range(len(parts))]
    for pattern in patterns:
        if "/" not in pattern:
            if any(fnmatch.fnmatchcase(part, pattern) for part in parts):
                return True
        elif any(
            fnmatch.fnmatchcase(prefix, form)
            for form in {pattern, pattern.replace("**/", "")}
            for prefix in prefixes
        ):
            return True
    return False


def python_script(file: Path) -> bool:
    """An extensionless script whose first line runs Python."""
    if file.suffix:
        return False
    try:
        with file.open("rb") as text:
            first = text.readline(200)
    except OSError:
        return False
    return first.startswith(b"#!") and b"python" in first


def python_comments(file: Path) -> dict[int, str]:
    """Each line's comment: a string that says `# noqa` is not one. A file that doesn't tokenize
    (half written) is read line by line from its first `#`."""
    try:
        text = file.read_text(errors="ignore")
    except OSError:
        return {}
    try:
        return {
            token.start[0]: token.string
            for token in tokenize.generate_tokens(io.StringIO(text).readline)
            if token.type == tokenize.COMMENT
        }
    except (tokenize.TokenError, SyntaxError):
        return {
            number: line[line.index("#") :]
            for number, line in enumerate(text.splitlines(), start=1)
            if "#" in line
        }
