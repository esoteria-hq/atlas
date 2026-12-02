"""Request-owned SDK event tasks and cancellation fences for their queued descendants."""

import asyncio
from typing import Any

from browser_use.browser.session import ResilientEventBus
from bubus import BaseEvent  # pyright: ignore[reportMissingTypeStubs] - bubus ships no type stubs


class RequestEventBus(ResilientEventBus):
    """Keep SDK ordering and handlers while draining cancelled action descendants."""

    def __init__(self) -> None:
        super().__init__()
        self._processing: dict[str, asyncio.Task[None]] = {}
        self._cancelled: set[str] = set()

    async def process_event(
        self,
        event: BaseEvent[Any],
        timeout: float | None = None,  # noqa: ASYNC109 - overrides the SDK's process_event, which takes it
    ) -> None:
        """Process once; a cancelled ancestor fences queued work and drains running work.

        Genuine caller cancellation propagates. Cancellation of a separately processed child
        completes that child without cancelling the SDK's shared queue loop.
        """
        if event.event_id in self._cancelled:
            self._cancelled.discard(event.event_id)
            event.event_mark_complete_if_all_handlers_completed()
            return
        processing = asyncio.create_task(super().process_event(event, timeout))
        self._processing[event.event_id] = processing
        try:
            await processing
        except asyncio.CancelledError:
            await self.cancel_descendants(event)
            # SDK processing pre-registers every handler; cancellation can precede later ones.
            for result in event.event_results.values():
                if result.status == "pending":
                    result.update(error=asyncio.CancelledError("Browser action cancelled"))
            event.event_mark_complete_if_all_handlers_completed()
            caller = asyncio.current_task()
            if caller is not None and caller.cancelling():
                raise
        finally:
            self._processing.pop(event.event_id, None)

    async def cancel_descendants(self, event: BaseEvent[Any]) -> None:
        """Fence this event's unprocessed descendants and cancel/join its running descendants.

        Other requests and independent browser notifications remain runnable. SDK cleanup
        exceptions are collected after cancellation, so they cannot prevent draining siblings.
        """
        pending = list(event.event_children)
        seen: set[str] = set()
        running: list[asyncio.Task[None]] = []
        while pending:
            child = pending.pop()
            if child.event_id in seen:
                continue
            seen.add(child.event_id)
            pending.extend(child.event_children)
            if child.event_status == "completed":
                continue
            processing = self._processing.get(child.event_id)
            if processing is None:
                self._cancelled.add(child.event_id)
            else:
                processing.cancel()
                running.append(processing)
        if running:
            await asyncio.gather(*running, return_exceptions=True)
