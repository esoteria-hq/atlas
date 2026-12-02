"""Rewrite the tool names written inside the bundled skills (`skills/**`: Atlas's own, the site
and connector guides, the imported Grok Bot, Muse and Template skills) from each tool's old name to
its name now (`atlas.tool_names`, .scratch/atlas-harness-v2/issues/13).

Whole words only, in prose and code spans alike, in every Markdown file and in the frontmatter's
`requires_tools`. A captured file kept byte for byte (a plugin's or a template's script) and a
package's SOURCE.json are never touched. An old name that stood for an argument says it after the
name now ("UpdateSkill (action delete)", "Shell (with the Mac's machineId)"); the old sends, whose
calls drafted the message on its card unless they asked to send now, are DraftExternalMessage; a
list naming one tool twice after the rewrite names it once, and a family of old tools named by
their prefix ("browser_* tools") is named by its app (`FAMILIES`).

Some old names are words too: one that is also plain English, or another product's own tool or
field, is rewritten only where a code span holds exactly it (`ALSO_A_WORD`), or never
(`NEVER_A_TOOL`), and a vendor's own tool of the same name in a guide is left alone
(`VENDORS_OWN`). `old_names_in` finds what the rewrite would change, which tests/skills holds at
none. Run from the repository root: `uv run python scripts/rewrite_skill_tool_names.py`, or with
`--check` to list what it would change and exit 1 when anything would.
"""

import fnmatch
import re
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

from atlas.tool_names import OLD_TOOL_ACTIONS, OLD_TOOL_NAMES, SPLIT_SENDS

ROOT = Path(__file__).resolve().parents[1]
SKILLS = "skills/"
# The files a rewrite reads: every Markdown file. A captured script, data or a package's
# provenance (SOURCE.json) is never changed.
_TEXT = (".md", ".mdc")

# Old names that are also plain words, or another product's field: rewritten only in a code span
# that holds exactly the name ("`routine` with action create"), never in prose ("a routine").
ALSO_A_WORD = frozenset({"routine", "memory", "open_items", "terminal"})
# Old names a skill only ever uses for something else: an HTTP verb or a diff ("patch"), a
# GitHub MCP action ("delete_file"), a credits card's field ("prospect_list") and a kept note's
# kind ("brief_note").
NEVER_A_TOOL = frozenset({"patch", "delete_file", "prospect_list", "brief_note"})
# A vendor's own tool or field that shares an old name, by the files (globs under skills/) that
# list it: Day.ai's and Affinity's MCP tools, Glean's memory tool and Twilio's memory field.
VENDORS_OWN: dict[str, frozenset[str]] = {
    "using-dayai/references/workflows.md": frozenset({"read_file"}),
    "using-affinity/references/workflows.md": frozenset({"search_files"}),
    "glean-*": frozenset({"memory"}),
    "twilio-conversation-intelligence/*": frozenset({"memory"}),
}

# Each old name's tool now, the old sends' being the draft card that their calls made.
_NOW: dict[str, str] = {
    **OLD_TOOL_NAMES,
    **{old: "DraftExternalMessage" for old in SPLIT_SENDS},
}
_ON_THE_MAC = " (with the Mac's machineId)"
# What an old name stood for besides its tool, said after the name now.
_IMPLIED: dict[str, str] = {
    **{
        old: " (" + ", ".join(f"{key} {value}" for key, value in implied.items()) + ")"
        for old, implied in OLD_TOOL_ACTIONS.items()
    },
    "mac_command_run": _ON_THE_MAC,
    "mac_file_read": _ON_THE_MAC,
    "mac_file_to_cloud_computer": _ON_THE_MAC,
    "mac_file_save": _ON_THE_MAC,
    # A question in a chat, where skills run, is SendToUser's widget
    # (docs/adr/2026-11-02-a-question-goes-last-and-ends-the-turn.md).
    "ask_user": " (type widget)",
}
_REWRITTEN = sorted((set(_NOW) - NEVER_A_TOOL), key=len, reverse=True)
# An old name as a whole word: not part of a longer name, a path, an address or a flag.
_OLD = re.compile(
    r"(?<![\w.\-/])(`?)(" + "|".join(map(re.escape, _REWRITTEN)) + r")(?![\w\-/])(`?)"
)
_REQUIRES = re.compile(r"^(requires_tools:\s*\[)([^\]]*)(\])", re.MULTILINE)
_FRONTMATTER = re.compile(r"\A---\n.*?\n---\n", re.DOTALL)
# One tool named again and again in a list once its old names became one name: "X or X",
# "`X`, `X` or `X`", "(X, X)".
_REPEATED = re.compile(
    r"(`?)\b(?P<name>[A-Z][A-Za-z]+)\b\1"
    r"(?:(?:,\s+|,?\s+(?:or|and)\s+|\s*/\s*)\1(?P=name)\b\1)+"
)
_NAMES_NOW = frozenset(_NOW.values())
# A family of old tools named by their shared prefix ("your own browser_* tools"), which no tool
# name now shares: said as the app or kind they work.
FAMILIES: dict[str, str] = {
    "browser": "browser",
    "github": "GitHub",
    "x_official": "X",
    "xquik": "Xquik",
    "instantly": "Instantly",
    "email": "email",
    "calendar": "calendar",
    "atlas_data": "data partner",
    "tiktok": "TikTok",
    "linkedin": "LinkedIn",
    "subagent": "Subagent",
    "slack": "Slack",
    "notion": "Notion",
}
_FAMILY = re.compile(r"`?(?<![\w.\-/])(" + "|".join(FAMILIES) + r")_\*`?")


def _vendors_own(path: str) -> frozenset[str]:
    """The old names `path` (under skills/) uses for a vendor's own tool or field."""
    return frozenset[str]().union(
        *(names for pattern, names in VENDORS_OWN.items() if fnmatch.fnmatch(path, pattern))
    )


def _matches(text: str, path: str) -> Iterator[re.Match[str]]:
    """Each old name in `text` the rewrite changes."""
    vendors = _vendors_own(path)
    for match in _OLD.finditer(text):
        name, quoted = match.group(2), bool(match.group(1) and match.group(3))
        if name in vendors or (name in ALSO_A_WORD and not quoted):
            continue
        yield match


def _replacement(match: re.Match[str], sentence: str) -> str:
    old, opened, closed = match.group(2), match.group(1), match.group(3)
    now = _NOW[old]
    if old in SPLIT_SENDS and "send_now" in sentence:
        now = OLD_TOOL_NAMES[old]
    quote = "`" if opened and closed else ""
    lead, tail = ("", "") if quote else (opened, closed)
    return f"{lead}{quote}{now}{quote}{_IMPLIED.get(old, '')}{tail}"


def _sentence_at(text: str, at: int) -> str:
    start = max(text.rfind(". ", 0, at), text.rfind("\n", 0, at))
    ends = [end for end in (text.find(". ", at), text.find("\n", at)) if end != -1]
    return text[start + 1 : min(ends) if ends else len(text)]


def _requires(match: re.Match[str]) -> str:
    names: list[str] = []
    for given in (part.strip() for part in match.group(2).split(",")):
        now = _NOW.get(given, given) if given not in NEVER_A_TOOL else given
        if given and now not in names:
            names.append(now)
    return f"{match.group(1)}{', '.join(names)}{match.group(3)}"


def _once(match: re.Match[str]) -> str:
    name = match.group("name")
    if name not in _NAMES_NOW:
        return match.group(0)
    return f"{match.group(1)}{name}{match.group(1)}"


def _split(text: str) -> tuple[str, re.Match[str] | None, str]:
    """`text` around its frontmatter's requires_tools line: the words before it, the line, and
    the words after it (all of `text` when it has no such line)."""
    frontmatter = _FRONTMATTER.match(text)
    requires = _REQUIRES.search(frontmatter.group(0)) if frontmatter else None
    if requires is None:
        return text, None, ""
    return text[: requires.start()], requires, text[requires.end() :]


def _prose(text: str, path: str) -> str:
    """`text`'s words with each old tool name in them as it is now."""
    pieces: list[str] = []
    last = 0
    for match in _matches(text, path):
        pieces += [
            text[last : match.start()],
            _replacement(match, _sentence_at(text, match.start())),
        ]
        last = match.end()
    pieces.append(text[last:])
    changed = _FAMILY.sub(lambda family: FAMILIES[family.group(1)], "".join(pieces))
    return _REPEATED.sub(_once, changed) if changed != text else text


def rewritten(text: str, path: str) -> str:
    """`text`, the file at `path` under skills/, with every old tool name in it as it is now."""
    before, requires, after = _split(text)
    listed = _requires(requires) if requires else ""
    return _prose(before, path) + listed + _prose(after, path)


def old_names_in(text: str, path: str) -> list[str]:
    """Each old tool name the file at `path` (under skills/) still names, in the order it does."""
    before, requires, after = _split(text)
    listed = [
        given
        for given in (part.strip() for part in (requires.group(2) if requires else "").split(","))
        if given in _NOW and given not in NEVER_A_TOOL
    ]
    in_words = [match.group(2) for words in (before, after) for match in _matches(words, path)]
    families = [f"{family.group(1)}_*" for family in _FAMILY.finditer(before + after)]
    return listed + in_words + families


def skill_files(root: Path = ROOT) -> list[str]:
    """Every Markdown file of the bundled skills git knows, as a path under the repository."""
    listed = subprocess.run(
        ["git", "ls-files", SKILLS], cwd=root, capture_output=True, text=True, check=True
    ).stdout.split("\n")
    return [path for path in listed if path.endswith(_TEXT)]


def main(argv: list[str]) -> int:
    check = "--check" in argv
    changed: list[str] = []
    for path in skill_files():
        file = ROOT / path
        text = file.read_text()
        now = rewritten(text, path.removeprefix(SKILLS))
        if now != text:
            changed.append(path)
            if not check:
                file.write_text(now)
    print("\n".join(changed) or "No skill names an old tool.")
    print(f"{len(changed)} files {'would change' if check else 'changed'}.", file=sys.stderr)
    return 1 if check and changed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
