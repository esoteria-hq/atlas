"""An added comment line in the desktop's code fits in 100 characters. The desktop's formatter
wraps code but leaves comments as written, and every one of nine agents given a desktop feature in
the instructions eval (2026-12-05) left a comment line past it; ruff holds Python's lines to the
same 100 (E501). A line holding a URL or a lint directive may run past, and the generated
contract types are left to their generator. `check_changes` runs this on added lines.
"""

import re

WIDTH = 100
DESKTOP = ("desktop/",)
# Written by scripts/gen_contracts.py from the Python contracts' docstrings, which ruff holds.
GENERATED = ("desktop/src/contract/generated.ts",)
SOURCE = (".ts", ".tsx", ".mjs", ".js", ".cjs")
COMMENT = re.compile(r"^\s*(?://|/\*|\*)")
URL = re.compile(r"https?://")
# A lint directive and its reason must stay on one line.
DIRECTIVE = re.compile(r"(?:eslint|oxlint)-disable|@ts-(?:expect-error|ignore)")


def problems(added: dict[str, list[tuple[int, str]]]) -> list[str]:
    return [
        f"{path}:{number}: a comment line of {len(text)} characters: rewrap the comment at "
        f"{WIDTH} (the formatter leaves comments as written)"
        for path, lines in added.items()
        if path.startswith(DESKTOP) and path.endswith(SOURCE) and path not in GENERATED
        for number, text in lines
        if len(text) > WIDTH
        and COMMENT.match(text)
        and not URL.search(text)
        and not DIRECTIVE.search(text)
    ]
