"""USER.md and MEMORY.md in Muse's layout: the sections each holds in their fixed order, a file's
text read into lines and written back, and the rules every save keeps
(docs/adr/2026-10-30-memory-follows-muses-files.md).

USER.md is the user's card (Name, What to call them, Timezone, Notes), then ## Context. MEMORY.md
is ## Facts, ## How you sell and ## Preferences. One fact per bullet line. A line may end with its
evidence as an HTML comment (`- Lives in Delhi. <!-- on=… learning=… -->`,
`atlas.memory.evidence`), kept as written; the model reads it in words, its ids left out.
"""

import re
from dataclasses import dataclass, replace
from typing import Literal

from atlas.memory.evidence import parse as parse_evidence

type Target = Literal["memory", "user"]
# How a render shows each line's evidence (`render`).
type Shown = Literal["kept", "in_words", "left_out"]
type Section = Literal[
    "name",
    "what_to_call_them",
    "timezone",
    "notes",
    "context",
    "facts",
    "how_you_sell",
    "preferences",
]


@dataclass(frozen=True)
class SectionRule:
    """A section: its file, its title as the file shows it, whether it is a field of USER.md's card
    (`- **Name:** …`), whether it holds one line at most, and whether its lines stay in the file
    when it makes room (never moved to Archived memory: a rule out of the prompt stops binding)."""

    key: Section
    target: Target
    title: str
    field: bool = False
    single: bool = False
    stays: bool = False


# Every section, in the order the files hold them.
SECTIONS: tuple[SectionRule, ...] = (
    SectionRule("name", "user", "Name", field=True, single=True, stays=True),
    SectionRule(
        "what_to_call_them", "user", "What to call them", field=True, single=True, stays=True
    ),
    SectionRule("timezone", "user", "Timezone", field=True, single=True, stays=True),
    SectionRule("notes", "user", "Notes", field=True),
    SectionRule("context", "user", "Context"),
    SectionRule("facts", "memory", "Facts"),
    SectionRule("how_you_sell", "memory", "How you sell"),
    SectionRule("preferences", "memory", "Preferences", stays=True),
)
RULES: dict[Section, SectionRule] = {rule.key: rule for rule in SECTIONS}
# Where a line goes when its words name no section: USER.md's Notes, MEMORY.md's Facts.
DEFAULT_SECTION: dict[Target, Section] = {"user": "notes", "memory": "facts"}
CHAR_LIMIT = 4_000

# How you sell's fields in the order the page asks them, each with the label its line starts with
# ("What we sell: …"). generated.ts carries them to the desktop.
SELLING_LABELS: dict[str, str] = {
    "what_we_sell": "What we sell",
    "who_buys": "Who buys it",
    "titles": "Titles we write to",
    "the_ask": "The ask",
    "proof": "Proof we cite",
    "do_not_contact": "Never contact",
    "geography_language": "Geography and language",
    "channel": "Channel",
    "win": "A win looks like",
    "postal_address": "Postal address (for cold email)",
    "customer_words": "Customers' own words",
    "objections": "Objections and our answers",
    "why_us": "Why they choose us",
}
# The label old USER.md entries about how the user likes Atlas to work started with; retired,
# since Preferences is their section.
RETIRED_PREFERS = "Prefers"

_TITLE: dict[Target, str] = {"user": "# USER.md", "memory": "# MEMORY.md"}
# Muse's guidance lines, kept as the template shows them.
_USER_GUIDANCE = (
    "_What you know about the person you're helping. Build this up over time, and don't assume "
    "what they haven't told you._"
)
_CONTEXT_GUIDANCE = (
    "_What they care about, what they're working on, what to avoid. You're getting to know a "
    "person, not building a dossier._"
)
_MEMORY_GUIDANCE = (
    "<!-- Your curated long-term memory: durable facts, how the user sells, and their "
    "preferences for how you work. Keep it tight: one fact per line. -->"
)

_LABELLED = re.compile(r"^\s*([^:\n]{1,40}?)\s*:\s*(.*)$", re.DOTALL)
_FIELD = re.compile(r"^-\s+\*\*([^*]+?):\*\*\s*(.*)$")
_BULLET = re.compile(r"^[-*]\s+(.*)$")
_NESTED = re.compile(r"^\s{2,}[-*]\s+(.*)$")
_EVIDENCE = re.compile(r"\s*<!--(.*?)-->\s*$")
_HEADING = re.compile(r"^##\s+(.+?)\s*$")
_BY_TITLE: dict[str, SectionRule] = {rule.title.casefold(): rule for rule in SECTIONS}
_BY_SELLING_LABEL = {label.casefold(): key for key, label in SELLING_LABELS.items()}


@dataclass(frozen=True)
class Line:
    """One fact: its section, its words (a card field's and a How you sell answer's starting with
    their label, "Name: Dana"), and its evidence as the file holds it ("" for none)."""

    section: Section
    text: str
    evidence: str = ""

    @property
    def target(self) -> Target:
        return RULES[self.section].target


@dataclass(frozen=True)
class Parsed:
    """A file read in the layout: its lines in section order, and the lines of its text the
    layout can't place (a hand edit outside it), which no write may drop."""

    lines: list[Line]
    unplaced: list[str]


def section_named(name: str, target: Target) -> Section | str:
    """The section of `target` called `name` ("How you sell", "how_you_sell"), or why there is
    none, naming the sections there are."""
    wanted = name.strip().replace("_", " ").casefold()
    rule = _BY_TITLE.get(wanted)
    if rule is not None and rule.target == target:
        return rule.key
    titles = ", ".join(f"'{r.title}'" for r in SECTIONS if r.target == target)
    if rule is not None:
        other = "memory" if target == "user" else "user"
        return f"'{rule.title}' is a section of target '{other}', not '{target}'."
    return f"No section '{name}' in target '{target}'. Use one of: {titles}."


def is_layout(raw: str) -> bool:
    """Whether a file's text is in the layout (it starts with its title), not Hermes's old
    `§`-separated entries."""
    first = next((line.strip() for line in raw.splitlines() if line.strip()), "")
    return first in _TITLE.values()


def parse(target: Target, raw: str) -> Parsed:
    """A file in the layout read into its lines, sorted into section order; its title, guidance,
    headings and empty fields are the template's, not lines."""
    lines: list[Line] = []
    unplaced: list[str] = []
    section: Section | None = None
    in_card = target == "user"
    for raw_line in raw.splitlines():
        stripped = raw_line.strip()
        if not stripped or _is_template(stripped):
            continue
        if heading := _HEADING.match(stripped):
            rule = _BY_TITLE.get(heading.group(1).casefold())
            if rule is None or rule.target != target or rule.field:
                unplaced.append(raw_line)
                section = None
            else:
                section, in_card = rule.key, False
            continue
        nested = _NESTED.match(raw_line)
        if in_card and section == "notes" and nested:
            # Before the card's fields: a note may itself start "**Role:** …", which only an
            # unindented line makes a field.
            lines.append(_line(RULES["notes"], nested.group(1)))
            continue
        if in_card and (field := _FIELD.match(stripped)):
            rule = _BY_TITLE.get(field.group(1).casefold())
            if rule is None or not rule.field:
                unplaced.append(raw_line)
                continue
            section = rule.key
            if value := field.group(2).strip():
                lines.append(_line(rule, value))
            continue
        bullet = nested or _BULLET.match(stripped)
        if not in_card and section is not None and bullet:
            lines.append(_line(RULES[section], bullet.group(1)))
        else:
            unplaced.append(raw_line)
    return Parsed(ordered(lines), unplaced)


def render(target: Target, lines: list[Line], *, evidence: Shown = "kept") -> str:
    """The file's whole text: its template with `lines` in place, each section's in their order.
    Each line's evidence is `kept` as the file holds it, shown `in_words` as the model reads it
    ("(you said in chat, Oct 30, 2026)", ids left out), or `left_out`."""

    def tail(line: Line) -> str:
        if not line.evidence or evidence == "left_out":
            return ""
        if evidence == "kept":
            return f" <!--{line.evidence}-->"
        read = parse_evidence(line.evidence)
        return "" if read is None else f" ({read.words()})"

    def bullet(line: Line, mark: str = "- ") -> str:
        return mark + _words_of(line) + tail(line)

    by_section = {
        rule.key: [line for line in lines if line.section == rule.key] for rule in SECTIONS
    }
    out = [_TITLE[target]]
    if target == "user":
        out.append(_USER_GUIDANCE)
        for rule in SECTIONS[:4]:
            held = by_section[rule.key]
            if rule.single:
                value = f" {_words_of(held[0])}{tail(held[0])}" if held else ""
                out.append(f"- **{rule.title}:**{value}")
            else:
                out.append(f"- **{rule.title}:**")
                out += [bullet(line, "  - ") for line in held]
        out += ["## Context", _CONTEXT_GUIDANCE, *map(bullet, by_section["context"])]
    else:
        out.append(_MEMORY_GUIDANCE)
        for rule in SECTIONS[5:]:
            out += [f"## {rule.title}", *map(bullet, by_section[rule.key])]
    return "\n".join(out) + "\n"


def used(target: Target, lines: list[Line]) -> int:
    """How many of the file's 4,000 characters its lines take: what they add to the empty
    template, evidence left out."""
    return len(render(target, lines, evidence="left_out")) - len(
        render(target, [], evidence="left_out")
    )


def ordered(lines: list[Line]) -> list[Line]:
    """`lines` in section order, each section's in the order given."""
    rank = {rule.key: i for i, rule in enumerate(SECTIONS)}
    return sorted(lines, key=lambda line: rank[line.section])


def place(target: Target, content: str, section: str | None) -> Line | str:
    """The model's words as a line of `target`, or why the layout refuses them, saying what to do
    instead. A section not named is read from the words' label (a card field's, a How you sell
    field's), else USER.md's Notes or MEMORY.md's Facts."""
    words = content.strip()
    if problem := _breaks_a_line(words):
        return problem
    label, value = _label_of(words)
    if label is not None and label.casefold() == RETIRED_PREFERS.casefold():
        return (
            "The 'Prefers:' label is retired: save the rule in section 'Preferences', in its "
            "own words without the label."
        )
    if section is not None and section.strip():
        named = section_named(section, target)
        if named not in RULES:
            return named
        return labelled(RULES[named], words)
    if label is not None and (rule := _BY_TITLE.get(label.casefold())) and rule.field:
        if target != "user":
            return f"'{rule.title}' is a field of target 'user'; save it there."
        return labelled(rule, value)
    if label is not None and label.casefold() in _BY_SELLING_LABEL:
        if target != "memory":
            return "How you sell is a section of target 'memory'; save the answer there."
        return Line("how_you_sell", words)
    return Line(DEFAULT_SECTION[target], words)


def labelled(rule: SectionRule, words: str) -> Line | str:
    """`words` as a line of `rule`'s section: a single field's with its label ("Name: Dana"), a How
    you sell answer refused without one of its labels."""
    words = words.strip()
    if problem := _breaks_a_line(words):
        return problem
    if rule.single:
        label, value = _label_of(words)
        bare = value if label is not None and label.casefold() == rule.title.casefold() else words
        if not bare:
            return f"{rule.title} needs a value."
        return Line(rule.key, f"{rule.title}: {bare}")
    if rule.key == "how_you_sell":
        label, _ = _label_of(words)
        if label is None or label.casefold() not in _BY_SELLING_LABEL:
            fields = ", ".join(f"'{name}:'" for name in SELLING_LABELS.values())
            return (
                f"How you sell holds only its labelled answers; start the line with one of "
                f"{fields} or save it under 'Facts'."
            )
    return Line(rule.key, words)


def with_words(line: Line, words: str) -> Line | str:
    """`line` saying `words` instead, in its own section: a labelled line keeps its label when
    the new words have none."""
    rule = RULES[line.section]
    if rule.key == "how_you_sell":
        label, _ = _label_of(words)
        if label is None or label.casefold() not in _BY_SELLING_LABEL:
            own, _ = _label_of(line.text)
            words = f"{own}: {words.strip()}"
    changed = labelled(rule, words)
    return changed if isinstance(changed, str) else replace(changed, evidence=line.evidence)


def check(target: Target, lines: list[Line]) -> str | None:
    """Why `lines` can't be the file's, or None: a line of another file, a single field holding
    two, two answers to one How you sell field."""
    seen: dict[str, Line] = {}
    for line in lines:
        rule = RULES[line.section]
        if rule.target != target:
            return f"'{rule.title}' belongs in target '{rule.target}', not '{target}'."
        key = rule.key if rule.single else None
        if rule.key == "how_you_sell":
            key = f"selling:{selling_key(line.text)}"
        if key is None:
            continue
        if key in seen:
            return (
                f"'{seen[key].text}' already answers that: forget that line (action forget, with "
                "its text), then write the new one, instead of adding a second one."
            )
        seen[key] = line
    return None


def selling_key(text: str) -> str | None:
    """The SELLING_LABELS key a line answers, or None."""
    label, _ = _label_of(text)
    return None if label is None else _BY_SELLING_LABEL.get(label.casefold())


def same_field(left: Line, right: Line) -> bool:
    """Whether two lines answer the same one-value card or How you sell field, even when their
    answers differ. Ordinary facts, notes, context and preferences have no such identity."""
    rule = RULES[left.section]
    return left.section == right.section and (
        rule.single
        or (
            rule.key == "how_you_sell"
            and (key := selling_key(left.text)) is not None
            and key == selling_key(right.text)
        )
    )


def value_of(text: str) -> str:
    """A labelled line's words after its label ("Dana" of "Name: Dana"); others as they are."""
    label, value = _label_of(text)
    return text if label is None else value


def _words_of(line: Line) -> str:
    """A line's words as its bullet shows them: a card field's after its label."""
    return value_of(line.text) if RULES[line.section].single else line.text


def _line(rule: SectionRule, raw: str) -> Line:
    evidence = ""
    if match := _EVIDENCE.search(raw):
        evidence, raw = match.group(1), raw[: match.start()]
    words = raw.strip()
    if rule.single:
        words = f"{rule.title}: {words}"
    return Line(rule.key, words, evidence)


def _is_template(stripped: str) -> bool:
    return (
        stripped in _TITLE.values()
        or (stripped.startswith("_") and stripped.endswith("_"))
        or (stripped.startswith("<!--") and stripped.endswith("-->"))
    )


def _breaks_a_line(words: str) -> str | None:
    """Why `words` can't be one bullet line, or None."""
    if not words:
        return "Content cannot be empty."
    # Any break `parse` splits at, U+2028 included, or a line could plant another section.
    if words.splitlines() != [words]:
        return "One fact per line: save each fact as its own entry, with no line breaks."
    if words.startswith("#"):
        return "An entry can't be a heading: the sections are fixed. Write the fact alone."
    if "<!--" in words or "-->" in words:
        return "An entry can't hold an HTML comment ('<!--', '-->'); write the fact alone."
    return None


def _label_of(words: str) -> tuple[str | None, str]:
    match = _LABELLED.match(words)
    if not match:
        return None, words
    return match.group(1).strip(), match.group(2).strip()
