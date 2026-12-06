"""A change to the words of a run's prompt is recorded in that prompt's sources file
(`atlas/harness/*_prompt_sources.md`), which names the modules whose words it records on its
`Prompt modules:` line. `check_changes` fails a change that adds a line of words (a string
holding a space, outside a comment or docstring) to one of those modules and leaves every
sources file naming it untouched, and a sources file naming a module that isn't in
`atlas/harness/`. A change to a module's code alone needs no record.
"""

from __future__ import annotations

import ast
import io
import re
import tokenize
from pathlib import Path
from typing import TypeGuard

HARNESS = "atlas/harness/"
SOURCES = "*_prompt_sources.md"
_MODULES_LINE = re.compile(r"^Prompt modules: (?P<modules>.+)$")
_MODULE = re.compile(r"`(?P<name>\w+\.py)`")
# A quoted string holding a space on one line of a module that doesn't parse: words, not an
# identifier or a key.
_WORDS = re.compile(r"""(?P<quote>["'])(?:(?!(?P=quote)).)*\s(?:(?!(?P=quote)).)*(?P=quote)""")


def problems(root: Path, added: dict[str, list[tuple[int, str]]], changed: set[str]) -> list[str]:
    records: dict[str, list[str]] = {}
    found: list[str] = []
    for sources in sorted((root / HARNESS).glob(SOURCES)):
        path = sources.relative_to(root).as_posix()
        for number, line in enumerate(sources.read_text().splitlines(), start=1):
            if (named := _MODULES_LINE.match(line)) is None:
                continue
            for module in _MODULE.findall(named.group("modules")):
                if not (root / HARNESS / module).is_file():
                    found.append(
                        f"{path}:{number}: names `{module}` on its Prompt modules line, which is "
                        f"not in {HARNESS}: name the module whose words this file records"
                    )
                records.setdefault(f"{HARNESS}{module}", []).append(path)
    for module, kept_in in sorted(records.items()):
        if any(path in changed for path in kept_in):
            continue
        says = _word_lines(root / module)
        words = next((number for number, _ in added.get(module, []) if number in says), None)
        if words is not None:
            found.append(
                f"{module}:{words}: changes the words of a run's prompt: record what changed and "
                f"why in {' or '.join(kept_in)}"
            )
    return found


def _word_lines(module: Path) -> set[int]:
    """The lines a string of words in code spans: a docstring or a comment is not one. A module
    that doesn't parse (half written) counts every line holding a quoted string of words, except
    one that starts with a comment or a docstring's quotes."""
    text = module.read_text(encoding="utf-8") if module.is_file() else ""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return {
            number
            for number, line in enumerate(text.splitlines(), start=1)
            if not line.strip().startswith(("#", '"""', "'''")) and _WORDS.search(line)
        }
    docstrings = {
        id(inner)
        for node in ast.walk(tree)
        if isinstance(node, ast.Expr) and _is_text(node.value)
        for inner in ast.walk(node.value)
    }
    lines: set[int] = set()
    for node in ast.walk(tree):
        if _is_text(node) and id(node) not in docstrings and _holds_space(node):
            lines.update(range(node.lineno, (node.end_lineno or node.lineno) + 1))
    return lines - _comment_lines(text)


def _comment_lines(text: str) -> set[int]:
    """The lines holding only a comment, such as one between the pieces of a split string."""
    return {
        token.start[0]
        for token in tokenize.generate_tokens(io.StringIO(text).readline)
        if token.type == tokenize.COMMENT and not token.line[: token.start[1]].strip()
    }


def _holds_space(node: ast.Constant | ast.JoinedStr) -> bool:
    """Whether the string's text, not its source, holds a space: an f-string's text is its parts
    outside the braces."""
    parts = node.values if isinstance(node, ast.JoinedStr) else [node]
    return any(
        isinstance(part, ast.Constant)
        and isinstance(part.value, str)
        and (" " in part.value or "\t" in part.value)
        for part in parts
    )


def _is_text(node: ast.AST) -> TypeGuard[ast.Constant | ast.JoinedStr]:
    return isinstance(node, ast.JoinedStr) or (
        isinstance(node, ast.Constant) and isinstance(node.value, str)
    )
