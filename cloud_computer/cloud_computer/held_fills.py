"""The values private fills typed that one Chrome's pages may still hold, and the elements they
typed them in: one record per page (Chrome target), owned by that Chrome's session.

A page with a record may hold a private value, so three things follow from it together. Chrome's
protocol is logged frame by frame at debug level, and any later frame reading the page's fields
could carry the value: while any page has a record, or a fill is typing, those log records are
dropped. Every answer the service gives hides the values (`answer_hiding`). And the privacy check
admits the elements the fill typed in (`credentials`), recorded by Chrome target and backend
node, which no page script can set or move, never by an attribute the page could write. A record
goes when a privacy check finds the page clear: no protected field holding a value, and no secret
the record holds anywhere in the page's address, markup, text or fields, since a form sent by GET
puts it in the next address and a page may echo it (`cleared`); or when Chrome closes (`close`).
Take over disowns the elements (`disown`), so a field the user types in is never admitted, while
the values stay hidden until the page is clear
(docs/adr/2026-10-29-a-page-holding-only-atlas-fills-can-be-read-hidden-and-submitted.md).
"""

import contextlib
import logging
from collections.abc import Generator
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

from pydantic import SecretStr

# The loggers that write Chrome's protocol frames.
_PROTOCOL_LOGGERS = ("websockets.client", "cdp_use.client")


@dataclass
class _FilledPage:
    """The elements of one page a fill typed in and still owns, every element it typed in, and
    every value it typed there, with the secret ones (not a username or plain words) apart."""

    elements: set[int] = field(default_factory=set[int])
    typed_in: set[int] = field(default_factory=set[int])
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
        self, target_id: str, element: int | None, value: SecretStr, *, secret: bool = True
    ) -> None:
        """A fill typed `value` into the page in `target_id`, in the element whose backend node
        is `element` (None when Chrome couldn't name it: then only hidden, never admitted). A
        `secret` value keeps the record while the page may show it anywhere."""
        page = self._pages.setdefault(target_id, _FilledPage())
        if element is not None:
            page.elements.add(element)
            page.typed_in.add(element)
        if value not in page.values:
            page.values.append(value)
        if secret and value not in page.secrets:
            page.secrets.append(value)
        self._hush()

    def owned(self, target_id: str) -> frozenset[int]:
        """The elements of the page in `target_id` a fill typed in and still owns."""
        page = self._pages.get(target_id)
        return frozenset(page.elements) if page else frozenset()

    def typed_in(self, target_id: str) -> frozenset[int]:
        """Every element of the page in `target_id` a fill typed in, owned or not: whatever they
        hold is left out of a page's snapshot, however short."""
        page = self._pages.get(target_id)
        return frozenset(page.typed_in) if page else frozenset()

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
        """Chrome is closing: no page of it holds a value any more."""
        self._pages.clear()
        self._hush()

    def values(self) -> set[str]:
        """Every value a page may still hold."""
        return {value.get_secret_value() for page in self._pages.values() for value in page.values}

    def _hush(self) -> None:
        """Drop protocol records exactly while a fill types or a page may hold a value."""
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
