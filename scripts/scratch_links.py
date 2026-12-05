"""A tracked file's added line never points into `.scratch/`: git ignores it, so the link is dead
for every reader but its writer, and dead for good in the public repo. The skills and the issue
tracker's notes say where local notes go, and may name it. `check_changes` runs this on the lines a
change adds; pointers from before the rule stay until their lines change.
"""

import re

POINTER = re.compile(r"(?<![\w/])\.scratch/[\w.<-]")
# Where local notes are written, not linked to: the skills that write them, the tracker's own note,
# git's ignore list, and this rule with its test.
MAY_NAME = (
    ".claude/",
    "docs/agents/",
    ".gitignore",
    "scripts/scratch_links.py",
    "tests/scripts/test_scratch_links.py",
)


def problems(added: dict[str, list[tuple[int, str]]]) -> list[str]:
    return [
        f"{path}:{number}: .scratch/ is gitignored, so this pointer is dead for every other "
        "reader: name an ADR (docs/adr/), a spec (docs/specs/) or the pull request instead"
        for path, lines in added.items()
        if not path.startswith(MAY_NAME)
        for number, text in lines
        if POINTER.search(text)
    ]
