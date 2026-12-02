"""A Rolodex page's body as the app folds it: one section per `## ` heading, each section's
markdown exactly as the page writes it, never shortened or rewritten
(docs/adr/2026-11-07-a-rolodex-page-leads-with-a-short-overview.md). A page written as prose
(before pages had sections) is split where a paragraph opens with a bold label ("**What changed
overnight.** …"), the label becoming its heading and the paragraph kept whole; prose before any
heading or label is "About them" (a company's "About the company"). The page's own `# Name` title
is left out, as the app heads the page with the name; the Uncertainties paragraph is a section of
its own, wherever the page has it. A heading the page repeats (two "**You said**" notes) is one
section holding each part in page order, where the page first has it. A heading inside fenced
code (three or more backticks or tildes, closed by as many) never opens a section. Pure: no
files, no model."""

import re
from dataclasses import dataclass

from atlas.store.rolodex_top_block import Kind

UNCERTAINTIES = "Uncertainties"

_HEADING = re.compile(r"^## +(\S.*?)\s*#*\s*$")
_TITLE = re.compile(r"^# +\S")
# A fence opens with three or more backticks or tildes and closes with as many or more of the same.
_FENCE = re.compile(r"^\s*(`{3,}|~{3,})")
_UNCERTAIN = re.compile(r"^(?:\*\*)?Uncertainties:(?:\*\*)?[ \t]*\S")
# A paragraph opening with a bold label of a few words ending in "." or ":" ("**Whose move it is:
# yours.**", "**What changed overnight.**").
_LABEL = re.compile(r"^\*\*([^*\n]{2,80}?)[.:]?\*\*")


@dataclass(frozen=True)
class Section:
    heading: str
    markdown: str


# The heading of what a page says before its first heading of its own.
_OPENING: dict[Kind, str] = {
    "company": "About the company",
    "deal": "About the deal",
    "topic": "About the topic",
}


def sections(body: str, kind: Kind) -> list[Section]:
    """The page's sections in the order it writes them, each section's markdown as written."""
    opening = _OPENING.get(kind, "About them")
    found: list[tuple[str, list[str]]] = []
    uncertain: list[str] = []
    heading, lines, labelled = opening, list[str](), False
    fence: str | None = None
    # Whether the line before was the Uncertainties paragraph's, which runs to a blank line.
    uncertain_runs = False
    for line in body.splitlines():
        fenced = fence is not None
        if marker := _FENCE.match(line):
            fence = _fence_after(fence, marker.group(1))
        if not fenced:
            if _TITLE.match(line) and not found and not "".join(lines).strip():
                continue
            uncertain_runs = bool(line.strip()) and (uncertain_runs or bool(_UNCERTAIN.match(line)))
            if uncertain_runs:
                uncertain.append(line)
                continue
            match = _HEADING.match(line)
            if match:
                found.append((heading, lines))
                heading, lines, labelled = match.group(1).strip(), [], True
                continue
            label = _LABEL.match(line)
            if label and not labelled and _starts_paragraph(lines):
                found.append((heading, lines))
                heading, lines = _label_words(label.group(1)), []
        lines.append(line)
    found.append((heading, lines))
    if uncertain:
        found.append((UNCERTAINTIES, uncertain))
    return _joined([Section(name, _trimmed(text)) for name, text in found if _trimmed(text)])


def _joined(found: list[Section]) -> list[Section]:
    """Each heading once, where the page first has it: a later section under the same heading,
    whatever its case, is added to the first, a blank line between. The overview previews each
    section by its heading, so two sections named alike would show one preview twice."""
    joined: dict[str, Section] = {}
    for each in found:
        first = joined.get(each.heading.casefold())
        joined[each.heading.casefold()] = (
            Section(first.heading, f"{first.markdown}\n\n{each.markdown}") if first else each
        )
    return list(joined.values())


def _fence_after(fence: str | None, marker: str) -> str | None:
    """The fence open after a line opening with `marker`: it opens one when none is, and closes
    the open one when it is as long or longer, of the same mark."""
    if fence is None:
        return marker
    return None if marker[0] == fence[0] and len(marker) >= len(fence) else fence


def _starts_paragraph(lines: list[str]) -> bool:
    return not lines or not lines[-1].strip()


def _label_words(label: str) -> str:
    return label.strip().rstrip(".:").strip()


def _trimmed(lines: list[str]) -> str:
    return "\n".join(lines).strip("\n")
