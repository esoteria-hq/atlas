"""A comment that excuses a stopgap (workaround, hack, for now, TODO and the like) names the record
that says why it stays: an ADR or spec (`docs/adr/…`, `docs/specs/…`) that is in the repo, or a
link to this repo's own GitHub issue or pull request, the repo read from its `origin` remote; with
no GitHub remote only the two folders count. A local note in `.scratch/` never does (git ignores
it), nor a Linear id. A comment naming a Linear issue (any case, `ESO 12` too) or a spec's code
fails on its own, record or not: neither is a file the repo holds. A spec's code is one of its
named families (`NAMED_CODE`), a section's bare id after "spec" ("per spec R12"), or one in a
list of codes in brackets or opening a line as its label ("R194: hover…") when the list is a
spec's (`_a_specs`). A capital and one digit is as often a name (cells A1 and B2, the F5 key, an
H1 heading, DeepSeek's R1), so it counts only beside a surer code, in a list of three, after a
word like "see", or in brackets that close their clause as a citation does ("lights first (P7).").
A spec named by its words ("the spec section 4.2", "the work-areas spec") needs a record too.
Without one the next agent copies the excuse, so `check_changes` fails an added comment line
saying one when its comment names no such record, saying which named record isn't one. A comment
is a run of comment lines that each start their line; one after code stands alone. Only comments
are read, in Python and the desktop's scripts, and Python's docstrings for all but "for now" and
"temporarily", which a docstring says of what the code does; a desktop test's title is read for a
Linear issue, a spec's code or a spec named by its words alone. Other strings and UI copy never
are, nor a spec's code in backticks; a Linear issue fails there too.
A word counts only as an excuse uses it: "temporary" before a word like fix or until, or ending its
clause (a "temporary folder" is a place); "temporarily" but not a service "temporarily down"; "for
now" opening the comment or a sentence, ending its clause, or before and, but or until ("a card
its run asks for now lands" is not one); "hack" but never "Hacker News" or the Hack font;
"interim" but not Deepgram's interim results; TODO, FIXME and XXX in capitals, and none quoted
("a line like 'todo: call Sam'"). Telling history or a stall (`HISTORY`, `STALL`) needs the same
record: history lives in git, so a comment says what the code does now. A pull request's bare
number (`PR_NUMBER`) is no record: its link is. "Old Atlas" is a port note on the file's first
comment and history past it. A vendor's "legacy" (Microsoft's legacy auth, a legacy mode, Stripe's
legacy ids), another project's pull request ("fixed upstream in pydantic (PR #9812)") and a plain
present fact ("the backend doesn't flush yet") are neither.
A line carrying `allow-word: <word>` lets a hit that is that word, or holds it as a whole word,
pass on that line, all but a Linear issue's id: a quotation or a vendor's name the check misreads.
Files ruff skips are not read (`suppressions`).
"""

from __future__ import annotations

import ast
import re
import subprocess
from pathlib import Path
from typing import NamedTuple

import suppressions
from check_docs import RECORD_REFERENCE

_CLAUSE_ENDS = r"\s*(?:$|[.,;:!?)\]—–-])"
EXCUSE = re.compile(
    r"\bwork-?arounds?\b"
    r"|\bhack(?:s|y|ed|ish|ing)?\b(?!\s+(?:font|nerd)\b)"
    r"|\bstop-?gaps?\b"
    r"|\bband-?aids?\b"
    r"|\bkludge[sy]?\b"
    r"|\b(?:quick|temp) fix(?:es)?\b"
    r"|\bfor the time being\b"
    r"|\binterim\b(?!\s+(?:results?|transcripts?)\b)"
    r"|\btemporary(?=\s+(?:fix|workaround|hack|patch|shim|measure|solution|until|while)\b)"
    r"|\bfor now(?=\s+(?:until|while)\b)"
    # Never one quoted as what a user wrote ("a line like 'todo: call Sam'").
    r"|(?:(?<=\"\"\")|(?<!['\"‘“]))(?:(?-i:\b(?:TODO|FIXME|XXX)\b)|\btodo:)",
    re.IGNORECASE,
)
# What a docstring may say of the code's own behaviour ("select a peer temporarily", "the orders to
# look for now", "bodies remain temporary"), and a comment only as an excuse; never a service's
# outage ("temporarily down").
SOFT_EXCUSE = re.compile(
    r"\btemporarily\b(?!\s+(?:down|unavailable|offline|unreachable|overloaded|busy)\b)"
    rf"|\btemporary(?={_CLAUSE_ENDS})"
    rf"|\bfor now(?={_CLAUSE_ENDS}|\s+(?:and|but|so|because|since)\b)",
    re.IGNORECASE,
)
# "For now" opening the comment or a sentence, past the comment's own marks (#, //, /*, *).
OPENING = re.compile(r"(?:\A|[.!?])[\s#/*]*\b(for now)\b", re.IGNORECASE)
_NO_STATE_CHAR = (
    r"(?:(?!\b(?:answered|answering|received|taken|heard|have|has|had|holds|stopped)\b)[^.;:(),])"
)
# What the engine's side would do once it catches up: a contract gap, not a present fact ("the
# backend doesn't flush yet when we quit").
_SERVES = (
    r"(?:send|serve|ship|support|expose|offer|carr(?:y|ies)|return|emit|provide|give|tell|know"
    r"|exist)\w*"
)
_OPENS = r"(?:\A|[.!?;])[\s#/*\"]*"
STALL = re.compile(
    r"\bnever checked live\b"
    # "Remove after the migration ships", "Keep until every user is past 0.1.10".
    rf"|{_OPENS}\b((?:remove|delete|drop)(?:\s+(?:this|it|these|them))?\s+(?:after|once)"
    r"|keep(?:\s+(?:this|it|these|them))?\s+until|needed\s+until)\b"
    r"|\buntil the next release\b"
    r"|\buntil the engine(?:'s\s[^.;:()]{1,30}?)?\s(?:serves|ships|supports|exposes|offers|exists"
    r"|can|sends an?)\b"
    rf"|\b(?:engines?|contract|backend)\b{_NO_STATE_CHAR}{{0,40}}?\b(?:not|no|doesn't|don't|isn't"
    rf"|can't)\s+(?:yet\s+)?{_SERVES}\b{_NO_STATE_CHAR}{{0,40}}?\byet\b"
    r"|\bnot\s+(?:in|on)\s+the\s+(?:[\w-]+\s+)?(?:contract|engine)\b[^.;:]{0,10}\byet\b"
    r"|\bno\s+backend\b[^.;:]{0,20}\byet\b",
    re.IGNORECASE,
)
# A vendor's legacy thing is its name ("Microsoft's legacy auth", "Legacy mode"), not Atlas's past.
_VENDOR_LEGACY = (
    r"(?:one|type|runtime|format|completion|file|form|protocol|office|mode|auth\w*|endpoint|api"
    r"|bios|sdk|edition|imap|smtp|pop3?)s?\b|\.\w"
)
# A third party whose "legacy" in the same clause is its own: "Stripe returns legacy card ids".
VENDOR = re.compile(
    r"\b(?:Microsoft|Outlook|Exchange|Office|Azure|Google|Gmail|Stripe|Slack|Notion|Apple|iCloud"
    r"|macOS|Windows|Chrome|Chromium|Electron|Safari|Firefox|GitHub|Zoom|Dropbox|Twilio|Ramp"
    r"|Plaid|Deepgram|OpenAI|Anthropic|HubSpot|Salesforce|Shopify|Python|Node|SQLite|Postgres)\b"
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
    rf"|(?<!'s )\blegacy\b(?!\s+(?:{_VENDOR_LEGACY}))"
    r"|\bkept so callers\b"
    # What someone did once: "we used to", "Previously, …", "changed in the rework".
    r"|\b(?:we|it|this|that|they|which|atlas)\s+used to\b|\bused to be\b"
    r"|(?:\A|[.!?])[\s#/*\"]*\b(previously)\b"
    r"(?=,|\s+(?:this|that|these|those|it|we|they|the|atlas)\b)"
    r"|\bpreviously\b(?=[^.;]{0,80}?\b(?:changed|rewritten|reworked|replaced|renamed|removed)\b)"
    r"|\b(?:was|were) (?:changed|rewritten|reworked) in\b"
    rf"|{_OPENS}\b(changed in|originally)\b"
    r"|\bkept for (?:an?\s+|the\s+)?old(?:er)?\b"
    r"|\bhot-?fix(?:es|ed)?\b"
    r"|\bbackwards?[- ]compat(?:ible|ibility)?\b"
    r"|\breviewers?\s+(?:asked|wanted|requested)\s+(?:for\s+)?(?:this|it|that)\b"
    r"|\bas\s+(?:the\s+|a\s+)?reviewers?\s+(?:suggested|asked|wanted|requested)\b"
    r"|\breview\b[^.;]{0,40}\bround\s+\d+\b",
    re.IGNORECASE,
)
# A pull request of Atlas's told by its bare number: "Moved here in PR #140", "(PR #140)". One a
# sentence places in another project ("fixed upstream in pydantic (PR #9812)") is theirs.
PR_NUMBER = re.compile(
    r"(?:\b(?:added|introduced|changed|moved|fixed|removed|renamed|landed|reverted)(?:\s+here)?"
    r"\s+(?:in|by|since)\s+|\()(?:PR|pull request)\s*#\d+",
    re.IGNORECASE,
)
_ELSEWHERE = re.compile(
    r"\bupstream\b"
    r"|\bin\s+(?!(?:the|this|that|a|an|its|our|atlas)\b)[\w.-]+\s+\((?:PR|pull request)",
    re.IGNORECASE,
)
# A spec named by its words, not its file: "section 4.2 of the work-areas spec", "per the spec
# section 4.2", "Spec section 4.2 says"; "the OpenAPI spec section 3" is a vendor's.
SPEC_NAMED = re.compile(
    r"\b(?:section|§)\s*\d+(?:\.\d+)*\s+of\s+the\s+[a-z][\w-]*\s+spec\b"
    r"|\bthe\s+[a-z]+(?:-[a-z]+)+\s+spec\b"
    rf"|(?:\b(?:the|per)\s+|{_OPENS})\b(spec(?:'s)?\s+(?:section|§)\s*\d+(?:\.\d+)*)",
    re.IGNORECASE,
)
# Where code came from; "an old Atlas" is a build the user has not updated.
PORT_NOTE = re.compile(r"(?<!\ban )\bold Atlas\b", re.IGNORECASE)
_LINEAR = re.compile(r"\beso[- ]\d+\b", re.IGNORECASE)
# A spec's named code, wherever it stands. An ADR's number is old Atlas's unless the sentence says
# whose ("ADR-0003 in the upstream LangChain repo"); a VERIFY code holds a digit (libcurl's
# VERIFY-PEER is a key).
NAMED_CODE = re.compile(
    r"\b(?:FIX-SPEC(?:-[A-Z0-9]+)*"
    r"|RULINGS(?:-[A-Z0-9]+)+"
    r"|(?:REDESIGN|DESIGN-ROUND)(?:-[A-Z0-9]+)+"
    r"|A-(?:KEYS|HELD)-\d+"
    r"|[A-Z]-R\d+|C\d+-R\d+|CP\d+-\d+|C\d+-\d+[a-z]?"
    r"|REVIEW-(?:\d+-\d+|FINAL)"
    r"|VERIFY(?:-[A-Z]+)*-[A-Z]*\d[A-Za-z0-9]*"
    r"|SAFETY-READ-[A-Z]\d+|WALK-[A-Z]\d+(?:-\d+)?"
    r"|FABLE-CRITERIA"
    r"|ADR-\d+(?![^.;\n]*\b(?:upstream|repo|repository|project)\b))(?![\w-])"
    # "engine ask 41" names an ask; "the engine asks 3 times" counts.
    r"|(?i:\b(?:engine|views|areas|pill) asks? \d+\b(?!\s+[a-z]))"
)
# A section's bare id: R and up to three digits, a capital and one or two, or a capital, a dash and
# one or two, each with perhaps a letter; never a lint rule (E501, R0913), a form (I-9, W-9), a
# grade (K-12) or arithmetic (N-1).
_BARE = r"(?:R\d{1,3}[a-z]?|(?![IKNW]-)[A-Z]-\d{1,2}[a-z]?|[A-Z]\d{1,2}[a-z]?)"
BARE_CODE = re.compile(_BARE)
# One only a spec's section carries: R and two or three digits, another capital and two (not a
# function key, F12), or a dash (not the day before, D-1, nor minutes before, T-5). A capital and
# one digit is as often a name: a cell (A1), a key (F5), a heading (H1), DeepSeek's R1, a lane (L2).
SURE_CODE = re.compile(r"R\d{2,3}[a-z]?|[A-EG-Z]\d{2}[a-z]?|(?![DIKNTW]-)[A-Z]-\d{1,2}[a-z]?")
_CODE = rf"(?:{_BARE}|[A-Z]-R\d+)(?![\w-])"
# What follows a bracket that ends its clause, as a citation does: "lights first (P7).".
_CITES = re.compile(r"""[ \t]*(?:\*/|\"\"\"|'''|[.,;:!?)\]—–]|\s*\Z)""")
# A key, a day before or minutes before, which a sentence may close on: "reloads (F5).".
_KEY = re.compile(r"F\d{1,2}|[DT]-\d{1,2}")
# A section's id said after the word: "per spec R12", "the spec's R5".
_SPEC_SAYS = re.compile(rf"\bspec(?:'s)?\s+(?:section\s+)?({_CODE})", re.IGNORECASE)
# Bare ids opening a line as its label: "R194: hover…", "M-20, S-6: the list…".
_LABEL = re.compile(rf"(?m)^[\s#/*\"'`]*({_CODE}(?:\s*,\s*{_CODE})*)\s*:(?!//)")
_GROUP = re.compile(r"\(([^()]*)\)|\[([^\[\]]*)\]")
_ITEM = re.compile(r"[^,;]+")
_TOKEN = re.compile(r"\S+")
_NUMBER = re.compile(r"\d+(?:\.\d+)*[a-z]?")
_RULING = re.compile(r"(?:\d+(?:\.\d+)*\s+)?rulings?\s+\d+(?:\.\d+)*", re.IGNORECASE)
# What else a list of a spec's codes holds: the words that point into a spec, the words that join
# a list and a comment's own marks.
_POINTERS = frozenset({"see", "per", "spec", "section", "item", "cf", "§"})
_LEADS = _POINTERS | {"and", "or", "also"}
_MARKS = frozenset({"*", "#", "//", "/*", "*/"})
_BACKTICKS = re.compile(r"`[^`\n]*`")
_ALLOW = re.compile(r"allow-word:\s*(\S+)")
_ALLOW_MARK = re.compile(r"allow-word:\s*\S+")
_LINK = re.compile(r"https?://[^\s()<>\"'`]+?/(?:issues|pull)/\d+")
_GITHUB = re.compile(r"github\.com[:/]([\w.-]+/[\w.-]+?)(?:\.git)?/?$")
_STRING = re.compile(r"""'(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*"|`(?:[^`\\]|\\.)*`""")
# A desktop test's title: the string `describe`, `it` or `test` takes first, or the call
# `.each(cases)` returns; never a string some other call's result takes (`render(foo)("Page")`).
_TITLE = re.compile(
    r"\b(?:describe|it|test)(?:\.(?:skip|only|todo|concurrent|fails))*"
    r"(?:\.each\((?:[^()]|\((?:[^()]|\([^()]*\))*\))*\))?\(\s*"
    r"""("(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*'|`(?:[^`\\]|\\.)*`)"""
)


class Comment(NamedTuple):
    text: str
    own_line: bool


# This check and its tests, which name what it looks for.
MAY_NAME = (
    "scripts/workaround_comments.py",
    "tests/scripts/test_check_changes_comments.py",
    "tests/scripts/test_check_changes_comment_probes.py",
    "tests/scripts/test_check_changes_spec_codes.py",
)
STOPGAP = "fix the cause"
PAST = "history lives in git: say what the code does now"
DELETE = "delete the reference and keep what the sentence still says true"
LINEAR = "a Linear issue"
BARE_NUMBER = "a pull request's bare number is no record"


class Phrase(NamedTuple):
    pattern: re.Pattern[str]
    lead: str
    in_header: bool = True
    in_docstrings: bool = True
    in_titles: bool = False


PHRASES = (
    Phrase(EXCUSE, STOPGAP),
    Phrase(SOFT_EXCUSE, STOPGAP, in_docstrings=False),
    Phrase(OPENING, STOPGAP, in_docstrings=False),
    Phrase(STALL, STOPGAP),
    Phrase(HISTORY, PAST),
    Phrase(PR_NUMBER, BARE_NUMBER),
    Phrase(SPEC_NAMED, DELETE, in_titles=True),
    Phrase(PORT_NOTE, PAST, in_header=False),
)


class Block(NamedTuple):
    lines: list[tuple[int, str]]
    docstring: bool = False
    title: bool = False


def records(repo: str | None) -> str:
    tracked = "an ADR or spec in docs/adr/ or docs/specs/"
    return f"{tracked}, or a link to an issue or pull request of {repo}" if repo else tracked


def fix(lead: str, repo: str | None, said: str = "") -> str:
    if lead == BARE_NUMBER and repo:
        number = said.rpartition("#")[2]
        link = f"https://github.com/{repo}/pull/{number}"
        return f"{lead}: link it ({link}), or say what the code does now"
    if lead == BARE_NUMBER:
        return f"{lead}: {PAST}"
    return (
        f"{lead}, or name the record that says why it stays in the same comment ({records(repo)})"
    )


def problems(root: Path, added: dict[str, list[tuple[int, str]]]) -> list[str]:
    found: list[str] = []
    skipped = suppressions.ruff_skips(root)
    repo = github_repo(root)
    for path, lines in added.items():
        if suppressions.ruff_skipped(path, skipped) or path in MAY_NAME:
            continue
        new = {number for number, _ in lines}
        header = _header_line(root / path)
        for block in _file_blocks(root / path, path):
            numbers = [number for number, _ in block.lines]
            text = "\n".join(words for _, words in block.lines)
            unmarked = _ALLOW_MARK.sub(lambda mark: " " * len(mark.group(0)), text)
            read = _BACKTICKS.sub(lambda span: " " * len(span.group(0)), unmarked)
            said_in = "a test title" if block.title else _said_in(block)
            found += [
                f"{path}:{number}: {said_in} names {name}, {why}: {DELETE}"
                for start, name, why in _dead(unmarked, read)
                if (number := numbers[text.count("\n", 0, start)]) in new
                and (why == LINEAR or not _allowed(text, start, name))
            ]
            unmet = _unmet(root, repo, text)
            if unmet is None:
                continue
            flagged: set[int] = set()
            for start, said, lead in _excuses(
                read, header=header in numbers, docstring=block.docstring, title=block.title
            ):
                number = numbers[text.count("\n", 0, start)]
                if number in new and number not in flagged and not _allowed(text, start, said):
                    flagged.add(number)
                    found.append(
                        f'{path}:{number}: {said_in} says "{said}" and {unmet}: '
                        f"{fix(lead, repo, said)}"
                    )
    return found


def _said_in(block: Block) -> str:
    return "a docstring" if block.docstring else "a comment"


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


def _allowed(text: str, start: int, said: str) -> bool:
    """Whether the line the hit at `start` begins on carries `allow-word:` with the hit's words or
    a whole word of them ("allow-word: a" lets no "hack" through)."""
    line = text.split("\n")[text.count("\n", 0, start)]
    return any(
        re.search(rf"(?<![\w-]){re.escape(word)}(?![\w-])", said, re.IGNORECASE)
        for word in _ALLOW.findall(line)
    )


def _unmet(root: Path, repo: str | None, text: str) -> str | None:
    """None when the comment names a real record, else what it names instead."""
    named: list[str] = []
    for record in RECORD_REFERENCE.findall(text):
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


def _dead(text: str, read: str) -> list[tuple[int, str, str]]:
    """Where each reference to what the repo holds no file for starts, its words and what it is: a
    Linear issue anywhere in `text`, a spec's code in `read`, which blanks what backticks quote."""
    code = "a spec's code the repo holds no file for"
    found = {(issue.start(), issue.group(0), LINEAR) for issue in _LINEAR.finditer(text)}
    found |= {(named.start(), named.group(0), code) for named in NAMED_CODE.finditer(read)}
    found |= {(start, bare, code) for start, bare in _section_ids(read)}
    return sorted(found)


def _section_ids(text: str) -> list[tuple[int, str]]:
    """Where each bare section id stands as only a spec puts one: after "spec", or in a list of
    codes in brackets or opening a line as its label when the list is a spec's (`_a_specs`); and
    each "ruling 2" in brackets."""
    found = [(said.start(1), said.group(1)) for said in _SPEC_SAYS.finditer(text)]
    for label in _LABEL.finditer(text):
        codes = re.finditer(_CODE, label.group(1))
        found += _a_specs([(label.start(1) + code.start(), code.group(0)) for code in codes])
    for group in _GROUP.finditer(text):
        inner = 1 if group.group(1) is not None else 2
        listed: list[tuple[int, str]] = []
        for item in _ITEM.finditer(group.group(inner)):
            at = group.start(inner) + item.start()
            ruling = _RULING.fullmatch(item.group(0).strip())
            if ruling:
                found.append((at + item.group(0).index(ruling.group(0)), ruling.group(0)))
                continue
            tokens = [
                (at + token.start(), token.group(0).rstrip(".:"))
                for token in _TOKEN.finditer(item.group(0))
            ]
            if all(_in_a_list_of_codes(word) for _, word in tokens):
                listed += tokens
        cites = _CITES.match(text, group.end()) is not None
        found += _a_specs(listed, cites=cites)
    return found


def _a_specs(listed: list[tuple[int, str]], *, cites: bool = False) -> list[tuple[int, str]]:
    """The bare ids in a list of codes when it is a spec's: one is sure (`SURE_CODE`), three or
    more stand together, a lead word ("see"), a named code or a Linear issue stands with them, or
    the list ends its clause as a citation does (`cites`) and holds no key (F5). A name stands by
    its noun inside the sentence: "cells (A1, B2) are", "Reload (F5) reloads"."""
    bare = [(start, word) for start, word in listed if BARE_CODE.fullmatch(word)]
    cited = cites and not any(_KEY.fullmatch(word) for _, word in bare)
    spec = (
        cited
        or len(bare) >= 3
        or any(
            SURE_CODE.fullmatch(word)
            or word.lower() in _POINTERS
            or NAMED_CODE.fullmatch(word)
            or _LINEAR.fullmatch(word)
            for _, word in listed
        )
    )
    return bare if spec else []


def _in_a_list_of_codes(word: str) -> bool:
    return (
        word.lower() in _LEADS
        or word in _MARKS
        or bool(BARE_CODE.fullmatch(word) or _NUMBER.fullmatch(word))
        or bool(NAMED_CODE.fullmatch(word) or _LINEAR.fullmatch(word))
    )


def _excuses(
    text: str, *, header: bool, docstring: bool, title: bool = False
) -> list[tuple[int, str, str]]:
    """Where each phrase needing a record starts in a comment, its words, and what to do instead.
    A test title is read for a spec named by its words alone."""
    found = [
        (match.start(match.lastindex or 0), match.group(match.lastindex or 0), phrase.lead)
        for phrase in PHRASES
        if (phrase.in_header or not header)
        and (phrase.in_docstrings or not docstring)
        and (phrase.in_titles or not title)
        for match in phrase.pattern.finditer(text)
        if not _theirs(text, match, phrase.pattern)
    ]
    return sorted(found)


def _theirs(text: str, match: re.Match[str], pattern: re.Pattern[str]) -> bool:
    """Whether a "legacy" or a pull request's number is a third party's, as its clause says."""
    clause = re.split(r"[.;:!?]\s", text[: match.start()])[-1]
    if pattern is HISTORY and match.group(0).lower() == "legacy":
        return VENDOR.search(clause) is not None
    if pattern is PR_NUMBER:
        sentence = clause + text[match.start() : match.end()]
        return _ELSEWHERE.search(sentence) is not None
    return False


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
        words = f" {title.group(1)[1:-1]} "
        found.append(Block(list(enumerate(words.split("\n"), start=first)), title=True))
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
