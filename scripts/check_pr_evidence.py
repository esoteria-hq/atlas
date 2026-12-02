"""A PR that changes what users see or what Atlas does names its verify-atlas run, or says why
nothing could be driven (CODING_STANDARDS.md, Definition of done, item 2).

A run id (`2026-11-08-06-06-54-11338`, as `$V up` prints it) anywhere in the description counts
as the run; the cases and evidence around it are the reviewer's to read. A line starting
`Nothing to drive:` with a reason stands in for a run: a change that waits on a person, a real
account or the cloud computer. Tests, docs, scripts, CI and the area guides need neither. A new
version of a coding agent (the weekly update's lockfiles) needs a run, of a real coding job: its
recorded checks can't see the agent's behaviour drift, and no reason stands in for that.

A driven change to a screen (the app's renderer, the website) also shows it: a `## Before and
after` section with at least two pictures `verify-atlas publish` put in this repo (a GitHub
`/raw/<commit>/<run id>/` link; a GIF counts), the screen on main and with the change. A line
starting `Nothing to show:` with a reason stands in for them: a refactor that changes no screen.
The description is read as GitHub renders it (markdown-it), so only a picture the reviewer sees
counts: not one in code, a comment or an escape.

    PR_BODY=... uv run python scripts/check_pr_evidence.py              CI: the PR's merge commit
    uv run python scripts/check_pr_evidence.py --body-file <description> before opening a PR
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path
from posixpath import normpath
from urllib.parse import urlsplit

from markdown_it import MarkdownIt
from markdown_it.token import Token

ROOT = Path(__file__).resolve().parent.parent
DRIVEN = (
    "atlas/",
    "desktop/src/",
    "desktop/native/",
    "desktop/canvas/",
    "desktop/web/",
    "cloud_computer/",
    "skills/",
    "config/",
)
SCREENS = ("desktop/src/renderer/", "desktop/src/canvas/", "desktop/web/")
NOT_DRIVEN_FOLDERS = {"tests", "Tests", "conformance"}
NOT_DRIVEN_FILES = {"AGENTS.md", "CLAUDE.md", "README.md", "contract.md"}
CODING_AGENT_LOCKFILES = tuple(
    f"cloud_computer/{agent}/package-lock.json"
    for agent in ("coding_agent", "claude_code", "codex")
)
RUN_ID = re.compile(r"\b\d{4}-\d{2}-\d{2}-\d{2}-\d{2}-\d{2}-\d+\b")
REASON = re.compile(r"^[\s>*-]*Nothing to drive:\s*(?P<why>.*)$", re.MULTILINE)
NO_PICTURES = re.compile(r"^[\s>*-]*Nothing to show:\s*(?P<why>.*)$", re.MULTILINE)
BEFORE_AND_AFTER = re.compile(r"Before and after\b", re.IGNORECASE)
REPO = os.environ.get("GITHUB_REPOSITORY", "esoteria-hq/atlas-agent")
# A picture `verify-atlas publish` put in this repo: /<owner>/<repo>/raw/<commit>/<run id>/<file>.
PUBLISHED = re.compile(
    rf"/(?P<repo>[^/]+/[^/]+)/raw/(?P<shown>[0-9a-f]{{40}}/{RUN_ID.pattern}/.+\.(?:png|jpe?g|gif))",
    re.IGNORECASE,
)


REASON_WORDS = 4


def needs_a_run(path: str) -> bool:
    parts = path.split("/")
    return (
        path.startswith(DRIVEN)
        and parts[-1] not in NOT_DRIVEN_FILES
        and not NOT_DRIVEN_FOLDERS & set(parts[:-1])
    )


def reasoned(pattern: re.Pattern[str], body: str) -> bool:
    return any(len(m.group("why").split()) >= REASON_WORDS for m in pattern.finditer(body))


class _ImgSources(HTMLParser):
    """The `src` of each <img> in a piece of HTML; a comment's content is never a tag."""

    def __init__(self) -> None:
        super().__init__()
        self.sources: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "img":
            self.sources += [value for name, value in attrs if name == "src" and value]


def _sources(token: Token) -> list[str]:
    if token.type == "image":
        return [str(token.attrGet("src") or "")]
    if token.type in ("html_inline", "html_block"):
        found = _ImgSources()
        found.feed(token.content)
        return found.sources
    return []


def _published(source: str) -> str | None:
    """The picture's `<commit>/<run id>/<file>` when it is one published into this repo."""
    url = urlsplit(source)
    found = PUBLISHED.fullmatch(normpath(url.path))
    ours = url.scheme == "https" and url.netloc.lower() == "github.com"
    return found["shown"] if ours and found and found["repo"].lower() == REPO.lower() else None


# GitHub hides an HTML comment wherever it sits in HTML; code never reaches here, so a `<!--` in
# code stays text.
COMMENT = re.compile(r"<!--.*?(?:-->|\Z)", re.DOTALL)


def _shown(piece: Token) -> str:
    if piece.type in ("softbreak", "hardbreak"):
        return "\n"
    if piece.type in ("html_inline", "html_block"):
        return COMMENT.sub("", piece.content)
    if piece.type == "image":
        # Its link names the run it came from.
        return f"{piece.content} {piece.attrGet('src') or ''}"
    return piece.content


def visible_text(tokens: list[Token]) -> str:
    """The words GitHub shows, a line per line: a comment's are hidden, so the template's hints
    are no one's evidence, and a `<!--` in code is only text."""
    blocks: list[str] = []
    for token in tokens:
        if token.type == "inline":
            blocks.append("".join(_shown(piece) for piece in token.children or []))
        elif token.type in ("fence", "code_block", "html_block"):
            blocks.append(_shown(token))
    return "\n".join(blocks)


def shown_pictures(tokens: list[Token]) -> set[str]:
    """The published pictures GitHub shows under a `Before and after` heading (levels 1 to 3),
    each once however its link is spelled."""
    shown: set[str] = set()
    inside = False
    for i, token in enumerate(tokens):
        if token.type == "heading_open" and int(token.tag[1:]) <= 3:
            inside = bool(BEFORE_AND_AFTER.match(visible_text([tokens[i + 1]]).strip()))
            continue
        for piece in [token, *(token.children or [])] if inside else []:
            shown |= {found for source in _sources(piece) if (found := _published(source))}
    return shown


def pictures_problem(changed: list[str], tokens: list[Token]) -> list[str]:
    screens = sorted(p for p in changed if p.startswith(SCREENS) and needs_a_run(p))
    if not screens or reasoned(NO_PICTURES, visible_text(tokens)):
        return []
    shown = shown_pictures(tokens)
    if len(shown) >= 2:
        return []
    listed = "\n".join(f"  {path}" for path in screens[:20])
    return [
        "This PR changes a screen:\n"
        f"{listed}\n"
        "Show it under a `## Before and after` heading: a screenshot on main and one with the "
        "change, put in this repo with `verify-atlas publish <evidence files>`, which prints the "
        "lines to paste (a GIF from `record` counts). If no screen looks different, add a line "
        "`Nothing to show: <why>` instead."
    ]


def problems(changed: list[str], body: str) -> list[str]:
    driven = sorted(path for path in changed if needs_a_run(path))
    tokens = MarkdownIt("commonmark").enable("table").parse(body)
    body = visible_text(tokens)
    updated = sorted(path for path in changed if path in CODING_AGENT_LOCKFILES)
    if updated and not RUN_ID.search(body):
        listed = "\n".join(f"  {path}" for path in updated)
        return [
            "This PR moves a coding agent's version:\n"
            f"{listed}\n"
            "Drive one real coding job on the new version with the verify-atlas skill and put "
            "the run id it printed, the job and its evidence in the description. Recorded checks "
            "can't see the agent's behaviour drift, so a `Nothing to drive:` line doesn't stand "
            "in for this run."
        ]
    if not driven:
        return []
    if RUN_ID.search(body):
        return pictures_problem(changed, tokens)
    if reasoned(REASON, body):
        return []
    listed = "\n".join(f"  {path}" for path in driven[:20])
    more = f"\n  and {len(driven) - 20} more" if len(driven) > 20 else ""
    return [
        "This PR changes what users see or what Atlas does:\n"
        f"{listed}{more}\n"
        "Drive it with the verify-atlas skill and put the run id it printed, each case and its "
        "evidence in the description (CODING_STANDARDS.md, Definition of done, item 2). If no "
        "run can reach it, add a line `Nothing to drive: <what it waits on>` instead."
    ]


def changed_files() -> list[str]:
    def git(*args: str) -> str:
        return subprocess.run(
            ["git", *args], cwd=ROOT, capture_output=True, text=True, check=True
        ).stdout.strip()

    # CI checks out the PR's merge commit, whose first parent is the base branch.
    if os.environ.get("GITHUB_ACTIONS"):
        base = "HEAD^1"
    else:
        base = git("merge-base", "origin/main", "HEAD")
    return git("diff", "--name-only", "--no-renames", base, "HEAD").splitlines()


def main(argv: list[str]) -> int:
    if argv[:1] == ["--body-file"] and len(argv) == 2:
        body = Path(argv[1]).read_text()
    elif not argv:
        body = os.environ.get("PR_BODY", "")
    else:
        print(__doc__, file=sys.stderr)
        return 2
    found = problems(changed_files(), body)
    for problem in found:
        print(problem, file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
