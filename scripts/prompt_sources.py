"""A change to the words of a run's prompt is recorded in that prompt's sources file
(`atlas/harness/*_prompt_sources.md`), which names the modules whose words it records on its
`Prompt modules:` line. `check_changes` fails a change that adds a line of words (a string
holding a space, outside a comment or docstring) to one of those modules and leaves every
sources file naming it untouched, and a sources file naming a module that isn't in
`atlas/harness/`. A change to a module's code alone needs no record.
"""

from __future__ import annotations

import re
from pathlib import Path

HARNESS = "atlas/harness/"
SOURCES = "*_prompt_sources.md"
_MODULES_LINE = re.compile(r"^Prompt modules: (?P<modules>.+)$")
_MODULE = re.compile(r"`(?P<name>\w+\.py)`")
# A string literal holding a space: words, not an identifier or a key.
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
        words = next((number for number, line in added.get(module, []) if _says(line)), None)
        if words is not None:
            found.append(
                f"{module}:{words}: changes the words of a run's prompt: record what changed and "
                f"why in {' or '.join(kept_in)}"
            )
    return found


def _says(line: str) -> bool:
    code = line.strip()
    return not code.startswith(("#", '"""', "'''")) and _WORDS.search(code) is not None
