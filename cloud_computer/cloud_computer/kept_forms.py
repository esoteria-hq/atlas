"""Forms kept in memory across a Chrome restart, never passwords or private-fill values."""

import contextlib
from collections.abc import Callable

from cloud_computer.browser_screen import TabForm
from cloud_computer.owned_browser import OwnedBrowser

_KEPT_FORMS = 16


class KeptForms:
    def __init__(self, limit: int = _KEPT_FORMS) -> None:
        self._limit = limit
        self._forms: dict[str | None, TabForm] = {}

    def keep(self, task_id: str | None, form: TabForm) -> None:
        if not form.fields:
            return
        self._forms.pop(task_id, None)
        self._forms[task_id] = form
        while len(self._forms) > self._limit:
            del self._forms[next(iter(self._forms))]

    def take(self, task_id: str | None, held_values: set[str]) -> TabForm | None:
        kept = self._forms.pop(task_id, None)
        if kept is None:
            return None
        cleaned = kept.without(held_values)
        return cleaned if cleaned.fields else None

    def discard(self, task_id: str | None) -> None:
        self._forms.pop(task_id, None)

    def clear(self) -> None:
        self._forms.clear()

    async def read(
        self, entry: OwnedBrowser, held_values: Callable[[], set[str]]
    ) -> TabForm | None:
        await entry.thawed_for_closing()
        form = await entry.browser.screen.form() if entry.browser.running else None
        return form.without(held_values()) if form is not None else None

    async def carry(
        self, entry: OwnedBrowser, task_id: str | None, held_values: Callable[[], set[str]]
    ) -> TabForm | None:
        live = await self.read(entry, held_values)
        kept = self.take(task_id, held_values())
        return live if live is not None else kept

    async def snapshot_shown(
        self, entry: OwnedBrowser, held_values: Callable[[], set[str]]
    ) -> None:
        browser = entry.browser
        if (
            not entry.shown
            or entry.closed_by_the_user
            or not browser.running
            or entry.mutex.locked()
        ):
            return
        with contextlib.suppress(Exception):
            form = await browser.screen.form()
            if (
                form is None
                or not entry.shown
                or entry.closed_by_the_user
                or entry.browser is not browser
                or entry.mutex.locked()
            ):
                return
            cleaned = form.without(held_values())
            if cleaned.fields:
                self.keep(entry.task_id, cleaned)
            else:
                self.discard(entry.task_id)
