"""A deal page and its entry in its company page's `deals`, the one home of the deal's stage,
amount and close date (docs/adr/2026-11-26-deals-and-topics-get-rolodex-pages.md)."""

from collections.abc import Callable, Mapping
from typing import Any, cast

from atlas.store.rolodex_top_block import TopBlock, TopBlockProblem, parse_top_block


def entry_problems(
    tops: Mapping[str, TopBlock | None],
    text_of: Callable[[str], str | None],
    before_of: Callable[[str], str | None],
) -> list[str]:
    """What is wrong with each deal page in `tops` that is new or names another entry than it
    did: its company page, as the change leaves it, has no deal of that name, or that deal doesn't
    link the page with `page:`."""
    problems: list[str] = []
    for path, top in tops.items():
        if top is None or top.kind != "deal":
            continue
        named = _entry_of(top)
        old = _top(before_of(path), path)
        if old is not None and _entry_of(old) == named:
            continue
        company, deal = named
        link = path.removesuffix(".md")
        found = _top(text_of(company + ".md"), company + ".md")
        entry = entry_named(found.fields if found and found.kind == "company" else None, deal)
        if entry is None:
            problems.append(
                f"{path} names the deal {deal!r} of {company}, which has no deal named {deal!r}:"
                " name one of its deals as its entry writes it, or add the deal there in the same"
                " change"
            )
        elif entry.get("page") != link:
            problems.append(
                f"{path}: its entry {deal!r} in {company}'s deals links it with page: {link};"
                " add that to the entry in the same change"
            )
    return problems


def entry_named(company: Mapping[str, Any] | None, deal: str) -> Mapping[str, Any] | None:
    """The deal named `deal` among the `deals` of a company page's top block fields, space
    aside."""
    if company is None:
        return None
    entries = cast("list[object]", company.get("deals") or [])
    return next(
        (
            cast("Mapping[str, Any]", entry)
            for entry in entries
            if isinstance(entry, dict)
            and str(cast("Mapping[str, Any]", entry).get("name", "")).strip() == deal
        ),
        None,
    )


def _entry_of(top: TopBlock) -> tuple[str, str]:
    return str(top.fields.get("company")), str(top.fields.get("deal", "")).strip()


def _top(text: str | None, path: str) -> TopBlock | None:
    if text is None:
        return None
    try:
        return parse_top_block(text, path)
    except TopBlockProblem:
        return None
