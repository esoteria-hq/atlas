"""Routes along the Rolodex's pages' links, for `FindRolodexRoutes`: how the user could reach a
person or company through people they are in touch with, and the line that ties each two pages."""

import re
from collections import deque
from typing import Any

from atlas.store import rolodex_pages as pages

type JsonObject = dict[str, Any]

MOST_STEPS = 3
MOST_ROUTES = 5


def routes(known: set[str], target: str) -> list[list[str]]:
    """Shortest routes from a page the user is in touch with to `target`, along links either
    way, through at most MOST_STEPS pages in the middle; fewest steps first."""
    found: list[list[str]] = []
    tied = pages.ties()
    queue = deque([[start] for start in sorted(known)])
    seen_at: dict[str, int] = {start: 0 for start in known}
    while queue and len(found) < MOST_ROUTES:
        route = queue.popleft()
        if len(route) > MOST_STEPS + 1:
            break
        for nxt in sorted(tied.get(route[-1], set())):
            if nxt in route or seen_at.get(nxt, len(route)) < len(route):
                continue
            if nxt == target:
                found.append([*route, nxt])
            elif nxt not in known:
                seen_at[nxt] = len(route)
                queue.append([*route, nxt])
    return found[:MOST_ROUTES]


def as_steps(route: list[str]) -> JsonObject:
    """A route as the tool answers it: each step with the line that ties its two pages."""
    steps: list[JsonObject] = []
    for here, there in zip(route, route[1:], strict=False):
        steps.append({"from": here, "to": there, "says": _tie(here, there) or _tie(there, here)})
    return {"steps": steps, "introductions": len(route) - 1}


def _tie(page_path: str, other: str) -> str | None:
    page = pages.read(page_path)
    if page is None:
        return None
    # The other page's path as a whole link, `[[people/sam]]` or `people/sam.md` or a top block's
    # `company: companies/northwind`, never the start of another's (`people/sam-lee`).
    named = re.compile(rf"(?<![\w-]){re.escape(other.removesuffix('.md'))}(?:\.md)?(?![\w-])")
    for line in page.text.splitlines():
        if named.search(line):
            return line.strip()[:300]
    return None
