"""A comment that excuses a stopgap (workaround, hack, for now, TODO and the like) names the record
that says why it stays: an ADR or spec (`docs/adr/…`, `docs/specs/…`) that is in the repo, or a
link to this repo's own GitHub issue or pull request, the repo read from its `origin` remote; with
no GitHub remote only the two folders count. A local note in `.scratch/` never does (git ignores
it), nor a Linear id. A comment naming a Linear issue or a spec's code (`SPEC_CODE`) fails on its
own, record or not: neither is a file the repo holds.
Without one the next agent copies the excuse, so `check_changes` fails an added comment line
saying one when its comment names no such record, saying which named record isn't one. A comment
is a run of comment lines that each start their line; one after code stands alone. Only comments
are read, in Python and the desktop's scripts, and Python's docstrings for all but a stopgap's
words; a desktop test's title is read for a Linear issue or a spec's code alone. Other strings and
UI copy never are.
A word counts only as an excuse uses it: "temporary" before a word like fix or until, or ending its
clause (a "temporary folder" is a place); "for now" opening the comment or a sentence, ending its
clause, or before and, but or until ("a card its run asks for now lands" is not one); "hack" but
never "Hacker News"; "interim" but not Deepgram's interim results; TODO, FIXME and XXX in
capitals. Telling history or a stall (`HISTORY`, `STALL`) needs the same record: history lives in
git, so a comment says what the code does now. "Old Atlas" is a port note on the file's first
comment and history past it.
Files ruff skips are not read (`suppressions`).
"""

from __future__ import annotations

import ast
import re
import subprocess
from pathlib import Path
from typing import NamedTuple

import suppressions

_CLAUSE_ENDS = r"\s*(?:$|[.,;:!?)\]—–-])"
EXCUSE = re.compile(
    r"\bwork-?arounds?\b"
    r"|\bhack(?:s|y|ed|ish|ing)?\b"
    r"|\bstop-?gaps?\b"
    r"|\bband-?aids?\b"
    r"|\bkludge[sy]?\b"
    r"|\b(?:quick|temp) fix(?:es)?\b"
    r"|\bfor the time being\b"
    r"|\binterim\b(?!\s+(?:results?|transcripts?)\b)"
    r"|\btemporarily\b"
    rf"|\btemporary(?={_CLAUSE_ENDS}|\s+(?:fix|workaround|hack|patch|shim|measure|solution|until"
    r"|while)\b)"
    rf"|\bfor now(?={_CLAUSE_ENDS}|\s+(?:and|but|until|while|so|because|since)\b)"
    r"|(?-i:\b(?:TODO|FIXME|XXX)\b)"
    r"|\btodo:",
    re.IGNORECASE,
)
# "For now" opening the comment or a sentence, past the comment's own marks (#, //, /*, *).
OPENING = re.compile(r"(?:\A|[.!?])[\s#/*]*\b(for now)\b", re.IGNORECASE)
_NO_STATE_CHAR = (
    r"(?:(?!\b(?:answered|answering|received|taken|heard|have|has|had|holds|stopped)\b)[^.;:(),])"
)
STALL = re.compile(
    r"\bnever checked live\b"
    r"|\buntil ESO-\d+"
    r"|\buntil the engine(?:'s\s[^.;:()]{1,30}?)?\s(?:serves|ships|supports|exposes|offers|exists"
    r"|can|sends an?)\b"
    rf"|\b(?:engines?|contract|backend)\b{_NO_STATE_CHAR}{{0,40}}?\b(?:not|no|doesn't|don't|isn't"
    rf"|can't)\b{_NO_STATE_CHAR}{{0,40}}?\byet\b"
    r"|\bnot\s+(?:in|on)\s+the\s+(?:[\w-]+\s+)?(?:contract|engine)\b[^.;:]{0,10}\byet\b"
    r"|\bno\s+backend\b[^.;:]{0,20}\byet\b",
    re.IGNORECASE,
)
HISTORY = re.compile(
    r"\blive 20\d\d-\d\d"
    # A run id told as when it happened, not one in backticks showing its form.
    r"|(?<!`)\b20\d\d-\d\d-\d\d-\d\d-\d\d-\d\d\b"
    r"|\b(?:made|kept|stored|written|saved|begun) before\b(?=[^.;:()]{0,60}?\b(?:was|were|existed"
    r"|rule|renamed?|rework|upgrade|20\d\d-))"
    r"|\bolder (?:desktop|engine|client|release|app)s?\b"
    r"|(?<!back to )\b(?:the|a) release before\b(?!\s+(?:this one\s+)?(?:still\s+)?(?:reads|writes"
    r"|records)\b)"
    r"|\blegacy\b(?!\s+(?:(?:one|type|runtime|format|completion|file|form|protocol|office)s?\b|\.\w))"
    r"|\bkept so callers\b",
    re.IGNORECASE,
)
# Where code came from; "an old Atlas" is a build the user has not updated.
PORT_NOTE = re.compile(r"(?<!\ban )\bold Atlas\b", re.IGNORECASE)
_RECORD_FILE = re.compile(r"docs/(?:adr|specs)/[\w.-]*\w")
_LINEAR = re.compile(r"\bESO-\d+\b")
SPEC_CODE = re.compile(
    r"\b(?:FIX-SPEC(?:-[A-Z0-9]+)*"
    r"|RULINGS(?:-[A-Z0-9]+)+"
    r"|(?:REDESIGN|DESIGN-ROUND)(?:-[A-Z0-9]+)+"
    r"|A-(?:KEYS|HELD)-\d+"
    r"|[A-Z]-R\d+|C\d+-R\d+|CP\d+-\d+|C\d+-\d+[a-z]?"
    r"|REVIEW-(?:\d+-\d+|FINAL)"
    r"|VERIFY(?:-[A-Za-z0-9]+)+"
    r"|SAFETY-READ-[A-Z]\d+|WALK-[A-Z]\d+(?:-\d+)?"
    r"|FABLE-CRITERIA"
    r"|ADR-\d+)(?![\w-])"
    # A section's id: R and its number, or a capital, a dash and one or two digits with perhaps a
    # letter; never a form (I-9, W-9), a grade (K-12) or arithmetic (N-1), a curve or a hash
    # (P-256, SHA-256).
    r"|(?<![\w-])(?:R\d+|(?![IKNW]-)[A-Z]-\d{1,2}[a-z]?)(?![\w-])"
    r"|(?i:\b(?:engine|views|areas|pill) asks? \d+\b)"
)
_LINK = re.compile(r"https?://[^\s()<>\"'`]+?/(?:issues|pull)/\d+")
_GITHUB = re.compile(r"github\.com[:/]([\w.-]+/[\w.-]+?)(?:\.git)?/?$")
_STRING = re.compile(r"""'(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*"|`(?:[^`\\]|\\.)*`""")
# A desktop test's title: the string `describe`, `it` or `test` takes first, or the call
# `.each(cases)` returns.
_TITLE = re.compile(
    r"(?:\b(?:describe|it|test)(?:\.(?:skip|only|todo|concurrent|fails))*|\))\(\s*"
    r"""("(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*'|`(?:[^`\\]|\\.)*`)"""
)


class Comment(NamedTuple):
    text: str
    own_line: bool


STOPGAP = "fix the cause"
PAST = "history lives in git: say what the code does now"


class Phrase(NamedTuple):
    pattern: re.Pattern[str]
    lead: str
    in_header: bool = True
    in_docstrings: bool = True


PHRASES = (
    Phrase(EXCUSE, STOPGAP, in_docstrings=False),
    Phrase(OPENING, STOPGAP, in_docstrings=False),
    Phrase(STALL, STOPGAP),
    Phrase(HISTORY, PAST),
    Phrase(PORT_NOTE, PAST, in_header=False),
)


class Block(NamedTuple):
    lines: list[tuple[int, str]]
    docstring: bool = False
    title: bool = False


def records(repo: str | None) -> str:
    tracked = "an ADR or spec in docs/adr/ or docs/specs/"
    return f"{tracked}, or a link to an issue or pull request of {repo}" if repo else tracked


def fix(lead: str, repo: str | None) -> str:
    return (
        f"{lead}, or name the record that says why it stays in the same comment ({records(repo)})"
    )


def problems(root: Path, added: dict[str, list[tuple[int, str]]]) -> list[str]:
    found: list[str] = []
    skipped = suppressions.ruff_skips(root)
    repo = github_repo(root)
    for path, lines in added.items():
        if suppressions.ruff_skipped(path, skipped):
            continue
        new = {number for number, _ in lines}
        header = _header_line(root / path)
        for block in _file_blocks(root / path, path):
            numbers = [number for number, _ in block.lines]
            text = "\n".join(words for _, words in block.lines)
            said_in = "a test title" if block.title else "a comment"
            found += [
                f"{path}:{number}: {said_in} names {name}, {why}: delete the reference, or name "
                f"{records(repo)}"
                for start, name, why in _dead(text)
                if (number := numbers[text.count("\n", 0, start)]) in new
            ]
            if block.title:
                continue
            unmet = _unmet(root, repo, text)
            if unmet is None:
                continue
            flagged: set[int] = set()
            for start, said, lead in _excuses(
                text, header=header in numbers, docstring=block.docstring
            ):
                number = numbers[text.count("\n", 0, start)]
                if number in new and number not in flagged:
                    flagged.add(number)
                    found.append(
                        f'{path}:{number}: a comment says "{said}" and {unmet}: {fix(lead, repo)}'
                    )
    return found


def github_repo(root: Path) -> str | None:
    """The `owner/name` of the GitHub repo the checkout's `origin` remote names, if it names one."""
    result = subprocess.run(
        ["git", "config", "--get", "remote.origin.url"],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    match = _GITHUB.search(result.stdout.strip())
    return match.group(1) if match else None


def _unmet(root: Path, repo: str | None, text: str) -> str | None:
    """None when the comment names a real record, else what it names instead."""
    named: list[str] = []
    for record in _RECORD_FILE.findall(text):
        if (root / record).is_file():
            return None
        named.append(f"names {record}, which isn't in the repo")
    for link in _LINK.findall(text):
        if repo is None:
            named.append(
                f"names {link}, which can't be checked (this checkout records no GitHub remote)"
            )
        elif re.match(rf"https?://(?:www\.)?github\.com/{re.escape(repo)}/", link, re.IGNORECASE):
            return None
        else:
            named.append(f"names {link}, which isn't an issue or pull request of {repo}")
    return named[0] if named else "names no record"


def _dead(text: str) -> list[tuple[int, str, str]]:
    """Where each reference to what the repo holds no file for starts, its words and what it is."""
    found = [(issue.start(), issue.group(0), "a Linear issue") for issue in _LINEAR.finditer(text)]
    found += [
        (code.start(), code.group(0), "a spec's code the repo holds no file for")
        for code in SPEC_CODE.finditer(text)
    ]
    return sorted(found)


def _excuses(text: str, *, header: bool, docstring: bool) -> list[tuple[int, str, str]]:
    """Where each phrase needing a record starts in a comment, its words, and what to do instead."""
    found = [
        (match.start(match.lastindex or 0), match.group(match.lastindex or 0), phrase.lead)
        for phrase in PHRASES
        if (phrase.in_header or not header) and (phrase.in_docstrings or not docstring)
        for match in phrase.pattern.finditer(text)
    ]
    return sorted(found)


def _header_line(file: Path) -> int:
    """The file's first line past a shebang, where its first comment says what it owns."""
    try:
        source = file.read_text(errors="ignore").splitlines()
    except OSError:
        return 0
    for number, line in enumerate(source, start=1):
        if line.strip() and not (number == 1 and line.startswith("#!")):
            return number
    return 0


def _file_blocks(file: Path, path: str) -> list[Block]:
    comments = _comments(file, path)
    blocks = [
        Block([(number, comments[number].text) for number in block]) for block in _blocks(comments)
    ]
    if path.endswith(suppressions.PYTHON) or suppressions.python_script(file):
        blocks += _docstrings(file)
    elif path.endswith(suppressions.SCRIPT) and ".test." in Path(path).name:
        blocks += _titles(file)
    return blocks


def _titles(file: Path) -> list[Block]:
    try:
        source = file.read_text(errors="ignore")
    except OSError:
        return []
    found: list[Block] = []
    for title in _TITLE.finditer(source):
        first = source.count("\n", 0, title.start(1)) + 1
        found.append(Block(list(enumerate(title.group(1).split("\n"), start=first)), title=True))
    return found


def _docstrings(file: Path) -> list[Block]:
    try:
        source = file.read_text(errors="ignore")
        tree = ast.parse(source)
    except (OSError, SyntaxError, ValueError):
        return []
    lines = source.splitlines()
    found: list[Block] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        first = node.body[0] if node.body else None
        if (
            isinstance(first, ast.Expr)
            and isinstance(first.value, ast.Constant)
            and isinstance(first.value.value, str)
        ):
            numbers = range(first.lineno, (first.end_lineno or first.lineno) + 1)
            found.append(Block([(number, lines[number - 1]) for number in numbers], docstring=True))
    return found


def _comments(file: Path, path: str) -> dict[int, Comment]:
    if path.endswith(suppressions.PYTHON) or suppressions.python_script(file):
        try:
            source = file.read_text(errors="ignore").splitlines()
        except OSError:
            return {}
        return {
            number: Comment(text, source[number - 1].lstrip().startswith("#"))
            for number, text in suppressions.python_comments(file).items()
        }
    if path.endswith(suppressions.SCRIPT):
        return _script_comments(file)
    return {}


def _blocks(comments: dict[int, Comment]) -> list[list[int]]:
    """The comments' line numbers, each run of consecutive comments that start their own line one
    comment; a comment after code stands alone."""
    blocks: list[list[int]] = []
    for number in sorted(comments):
        last = blocks[-1][-1] if blocks else -1
        if last == number - 1 and comments[number].own_line and comments[last].own_line:
            blocks[-1].append(number)
        else:
            blocks.append([number])
    return blocks


def _script_comments(file: Path) -> dict[int, Comment]:
    """Each line's comment in a script: what follows `//`, or what lies inside `/* */`, which may
    span lines. A string's `//` (a URL) opens none. A template string spanning lines is read as
    code."""
    try:
        text = file.read_text(errors="ignore")
    except OSError:
        return {}
    comments: dict[int, Comment] = {}
    in_block = False
    for number, line in enumerate(text.splitlines(), start=1):
        own_line = in_block or line.lstrip().startswith(("//", "/*"))
        said: list[str] = [""] if in_block else []
        rest = line
        while rest:
            if in_block:
                inside, closed, rest = rest.partition("*/")
                said.append(inside)
                in_block = not closed
                continue
            code = _STRING.sub(lambda string: "_" * len(string.group(0)), rest)
            opens = [at for at in (code.find("//"), code.find("/*")) if at >= 0]
            if not opens:
                break
            at = min(opens)
            if code.startswith("//", at):
                said.append(rest[at + 2 :])
                break
            in_block, rest = True, rest[at + 2 :]
        if said:
            comments[number] = Comment(" ".join(said), own_line)
    return comments
