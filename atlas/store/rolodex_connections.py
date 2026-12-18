"""Connection paths shown on a People page: mutual contacts, multi-hop warm paths, and people a
contact can introduce the user to, each with the plain tie line between pages."""

from __future__ import annotations

import re
from collections import deque
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from atlas.store import rolodex_pages as pages
from atlas.store import rolodex_people

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from atlas.store.rolodex_page_index import IndexedPage

type ConnectionKind = Literal["mutual", "path", "intro"]

_MAX_MUTUAL = 3
_MAX_PATHS = 2
_MAX_INTROS = 3

_MD_LINK = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_WIKI_LINK = re.compile(r"\[\[([^\]]+)\]\]")
_RAW_PARENS = re.compile(r"\s*\([^)]*raw/[^)]*\)")
_RAW_PATH = re.compile(r"\braw/[^\s)]+")
_SPACES = re.compile(r"\s+")
_PUNCT_SPACE = re.compile(r"\s+([.,;:])")


@dataclass(frozen=True)
class FoundConnection:
    kind: ConnectionKind
    via: tuple[str, ...]
    reason: str | None


@dataclass(frozen=True)
class _Graph:
    people: Mapping[str, IndexedPage]
    touched: set[str]
    tied: Mapping[str, set[str]]
    names: Mapping[str, str]


def connections_for(path: str, every: Sequence[IndexedPage]) -> list[FoundConnection]:
    """Return mutual contacts, 2-hop warm paths through people, and unmet people directly tied
    to `path`."""
    people = {page.path: page for page in every if page.kind == "person"}
    graph = _Graph(
        people=people,
        touched={
            p for p, page in people.items() if rolodex_people.in_touch(page) and not _excluded(page)
        },
        tied=pages.ties(),
        names={page.path: page.name for page in every},
    )
    direct_tied = graph.tied.get(path, set())

    mutual_paths = sorted((direct_tied & graph.touched) - {path})[:_MAX_MUTUAL]
    mutuals = [
        FoundConnection(
            kind="mutual",
            via=(mid,),
            reason=_tie_reason(path, mid, graph.names)
            or _role_summary(graph.people.get(mid), graph.names),
        )
        for mid in mutual_paths
    ]
    paths = _two_hop_paths(path, graph, set(mutual_paths))
    already_shown = {p for conn in paths for p in conn.via}

    intros: list[FoundConnection] = []
    if path in graph.people:
        targets = sorted(
            p
            for p in direct_tied
            if p in graph.people
            and p != path
            and p not in graph.touched
            and p not in already_shown
            and not _excluded(graph.people[p])
            and graph.people[p].top.get("relationship") != "not_needed"
        )[:_MAX_INTROS]
        intros = [
            FoundConnection(
                kind="intro",
                via=(target,),
                reason=_tie_reason(path, target, graph.names)
                or _role_summary(graph.people.get(target), graph.names),
            )
            for target in targets
        ]
    return [*mutuals, *paths, *intros]


def _excluded(page: IndexedPage) -> bool:
    return bool(page.top.get("pitch") or page.top.get("left_out"))


def _two_hop_paths(target: str, graph: _Graph, already_mutual: set[str]) -> list[FoundConnection]:
    """Find shortest 2-intermediate-person paths from a known person to `target`."""
    starts = sorted(p for p in graph.touched if p != target and p not in already_mutual)
    queue: deque[tuple[str, str]] = deque()
    for start in starts:
        for mid in sorted(graph.tied.get(start, set())):
            if (
                mid in graph.people
                and mid != target
                and mid not in graph.touched
                and not _excluded(graph.people[mid])
            ):
                queue.append((start, mid))

    found: list[FoundConnection] = []
    used_mids: set[str] = set()
    while queue and len(found) < _MAX_PATHS:
        start, mid = queue.popleft()
        if mid in used_mids:
            continue
        if target in graph.tied.get(mid, set()):
            used_mids.add(mid)
            reason = (
                _tie_reason(mid, target, graph.names)
                or _tie_reason(start, mid, graph.names)
                or _role_summary(graph.people.get(mid), graph.names)
            )
            found.append(FoundConnection(kind="path", via=(start, mid), reason=reason))
    return found


def _tie_reason(a: str, b: str, names: Mapping[str, str]) -> str | None:
    raw = _raw_tie(a, b) or _raw_tie(b, a)
    if raw is None:
        return None
    return _clean_line(raw, names)


def _raw_tie(page_path: str, other: str) -> str | None:
    page = pages.read(page_path)
    if page is None:
        return None
    stem = other.removesuffix(".md")
    named = re.compile(rf"(?<![\w-]){re.escape(stem)}(?:\.md)?(?![\w-])")
    in_frontmatter = False
    for index, line in enumerate(page.text.splitlines()):
        stripped = line.strip()
        if index == 0 and stripped == "---":
            in_frontmatter = True
            continue
        if in_frontmatter:
            if stripped == "---":
                in_frontmatter = False
            continue
        if named.search(line):
            return stripped
    return None


def _clean_line(line: str, names: Mapping[str, str]) -> str | None:
    text = re.sub(r"^[-*]\s+", "", line.strip())
    text = _RAW_PARENS.sub("", text)

    def _wiki_name(match: re.Match[str]) -> str:
        raw = match.group(1).strip()
        key = raw if raw.endswith(".md") else f"{raw}.md"
        if key in names:
            return names[key]
        slug = raw.removesuffix(".md").rsplit("/", 1)[-1]
        return " ".join(part[:1].upper() + part[1:] for part in slug.split("-") if part)

    text = _WIKI_LINK.sub(_wiki_name, text)
    text = _MD_LINK.sub(r"\1", text)
    text = _RAW_PATH.sub("", text)
    text = _SPACES.sub(" ", text).strip()
    text = _PUNCT_SPACE.sub(r"\1", text)
    if not text:
        return None
    return text[:240]


def _role_summary(page: IndexedPage | None, names: Mapping[str, str]) -> str | None:
    if page is None:
        return None
    title = str(page.top.get("title") or "").strip()
    company_ref = str(page.top.get("company") or "").strip()
    company = names.get(f"{company_ref}.md") if company_ref else None
    if title and company:
        return f"{title} at {company}."
    if title:
        return f"{title}."
    if company:
        return f"At {company}."
    return None
