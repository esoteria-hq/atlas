"""The values private fills typed that one Chrome's pages may still hold, and the elements they
typed them in: one record per page (Chrome target), owned by that Chrome's session.

While a page has a record its values are hidden and Chrome's protocol frames go unlogged
(docs/adr/2026-10-29-a-page-holding-only-atlas-fills-can-be-read-hidden-and-submitted.md).
"""

import contextlib
import logging
from collections.abc import Generator
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

from pydantic import SecretStr

_PROTOCOL_LOGGERS = ("websockets.client", "cdp_use.client")


@dataclass
class _FilledPage:
    elements: dict[str, set[int]] = field(default_factory=dict[str, set[int]])
    typed_in: dict[str, set[int]] = field(default_factory=dict[str, set[int]])
    values: list[SecretStr] = field(default_factory=list[SecretStr])
    secrets: list[SecretStr] = field(default_factory=list[SecretStr])


class _DropAll(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        return False


class HeldFills:
    """What private fills left in one Chrome's pages. Not thread-safe: the event loop's alone."""

    def __init__(self) -> None:
        self._pages: dict[str, _FilledPage] = {}
        self._typing = 0
        self._drop = _DropAll()
        self._hushed = False

    @contextlib.contextmanager
    def typing(self, target_id: str) -> Generator[None]:
        """Protocol records are dropped while a fill types into the page in `target_id`; if the
        typing fails part-way, the page is taken to hold a value until it is found clear."""
        self._typing += 1
        self._hush()
        try:
            yield
        except BaseException:
            self._pages.setdefault(target_id, _FilledPage())
            raise
        finally:
            self._typing -= 1
            self._hush()

    def filled(
        self,
        target_id: str,
        element: int | None,
        value: SecretStr,
        *,
        secret: bool = True,
        element_target: str | None = None,
    ) -> None:
        """A fill typed `value` into the page in `target_id`, in the element whose backend node
        is `element` on `element_target` (or `target_id` when in the top document; None when Chrome
        couldn't name it: then only hidden, never admitted). A `secret` value keeps the record while
        the page may show it anywhere."""
        page = self._pages.setdefault(target_id, _FilledPage())
        if element is not None:
            owner = element_target or target_id
            page.elements.setdefault(owner, set()).add(element)
            page.typed_in.setdefault(owner, set()).add(element)
        if value not in page.values:
            page.values.append(value)
        if secret and value not in page.secrets:
            page.secrets.append(value)
        self._hush()

    def owned(self, target_id: str) -> frozenset[int]:
        """The top-document elements of the page in `target_id` a fill typed in and still owns."""
        page = self._pages.get(target_id)
        return frozenset(page.elements.get(target_id, ())) if page else frozenset()

    def owned_by_target(self, target_id: str) -> dict[str, frozenset[int]]:
        """Each target's elements (the top page or an OOPIF inside it) owned by `target_id`'s
        fills."""
        page = self._pages.get(target_id)
        if not page:
            return {}
        return {owner: frozenset(nodes) for owner, nodes in page.elements.items() if nodes}

    def typed_in(self, target_id: str) -> frozenset[int]:
        """Every element on `target_id` (whether a top page or an OOPIF inside one) a fill typed
        in, owned or not: whatever they hold is left out of a page's snapshot, however short."""
        nodes: set[int] = set()
        for page in self._pages.values():
            if found := page.typed_in.get(target_id):
                nodes.update(found)
        return frozenset(nodes)

    def typed_in_by_target(self, target_id: str) -> dict[str, frozenset[int]]:
        """Each target's elements (the top page or an OOPIF inside it) typed in under
        `target_id`."""
        page = self._pages.get(target_id)
        if not page:
            return {}
        return {owner: frozenset(nodes) for owner, nodes in page.typed_in.items() if nodes}

    def secrets(self, target_id: str) -> list[str]:
        """The secret values the page in `target_id` may still hold, to look for in it."""
        page = self._pages.get(target_id)
        return [value.get_secret_value() for value in page.secrets] if page else []

    def cleared(self, target_id: str) -> None:
        """No field on the page in `target_id` holds a value any more, and the page shows none of
        its secrets."""
        self._pages.pop(target_id, None)
        self._hush()

    def disown(self) -> None:
        """The user took over: what was filled is theirs now, so the privacy check admits none of
        it; its values stay hidden until each page is clear."""
        for page in self._pages.values():
            page.elements.clear()

    def close(self) -> None:
        self._pages.clear()
        self._hush()

    def values(self) -> set[str]:
        return {value.get_secret_value() for page in self._pages.values() for value in page.values}

    def _hush(self) -> None:
        hushed = self._typing > 0 or bool(self._pages)
        if hushed == self._hushed:
            return
        self._hushed = hushed
        for name in _PROTOCOL_LOGGERS:
            logger = logging.getLogger(name)
            if hushed:
                logger.addFilter(self._drop)
            else:
                logger.removeFilter(self._drop)


@runtime_checkable
class _Holding(Protocol):
    @property
    def held_fills(self) -> HeldFills: ...


def of(page: object) -> HeldFills | None:
    """The record of the Chrome that browser-use's `page` belongs to; None for a page of a
    session the service didn't start (it has no fills)."""
    session = getattr(page, "_browser_session", None)
    return session.held_fills if isinstance(session, _Holding) else None
