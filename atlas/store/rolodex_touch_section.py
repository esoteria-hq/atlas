"""A person's page's Touches section (`HEADING`): every email thread and meeting with them, which
code keeps from the user's mail and calendar and a page the model writes never changes
(.scratch/rolodex-every-person/spec.md, decision 5). Only a person page has one: words under the
heading on any other page are that page's own. Code keeps it last on the page; wherever a write
moves it, it runs from its heading, a line of its own below the top block, to the next `## `
heading. Its heading is its own, so a `## Touches` section the model wrote under the old rules
stays the model's."""

import re

from atlas.store.rolodex_top_block import kind_of_path, split_page

HEADING = "## Touches from mail and calendar"
_HEADING_LINE = re.compile(rf"^{re.escape(HEADING)}[ \t]*$", re.MULTILINE)


def has_touches(path: str) -> bool:
    """Whether the page at `path` keeps a Touches section: a person page does, no other."""
    return kind_of_path(path) == "person"


def split(text: str) -> tuple[str, str]:
    """The page without its Touches section, and the section (empty when it has none)."""
    _, body = split_page(text)
    found = _HEADING_LINE.search(text, len(text) - len(body))
    if found is None:
        return text, ""
    start = found.start()
    after = text.find("\n## ", found.end())
    end = len(text) if after < 0 else after + 1
    return text[:start] + text[end:], text[start:end]


def joined(body: str, section: str) -> str:
    """The page `body` ending with `section`, one blank line between them."""
    if not section:
        return body
    return f"{body.rstrip()}\n\n{section}"
