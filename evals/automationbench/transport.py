"""The HTTP under one of Atlas's providers in the eval: sign-in goes to the tests' fake of the app
(so Atlas connects as it does for a user), and once the bench is switched on, the app's data calls
go to AutomationBench's world instead, translated each way."""

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass

import httpx

from evals.automationbench.calls import App
from evals.automationbench.world import Asked, Simulation


@dataclass(frozen=True)
class Call:
    """One data call that reached the world, for the report: a call AutomationBench answers with
    an error is often the harness's gap rather than Atlas's mistake."""

    method: str
    url: str
    status: int
    # Answered here, not by AutomationBench (an account's bookkeeping it doesn't simulate).
    here: bool
    # What a write sent, as the world got it; empty for a read.
    sent: str = ""


class BenchTransport(httpx.AsyncBaseTransport):
    def __init__(
        self, sign_in: httpx.AsyncBaseTransport, world: Simulation, apps: Sequence[App]
    ) -> None:
        self._sign_in = sign_in
        self._world = world
        self._apps = list(apps)
        self.on = False
        self.calls: list[Call] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if self.on:
            await request.aread()
        app = next((a for a in self._apps if a.owns(request)), None) if self.on else None
        if app is None:
            return await self._sign_in.handle_async_request(request)
        response = app.answer_here(request)
        here = response is not None
        if response is None:
            response = await app.answer(request, self._fetch)
        sent = request.content.decode(errors="replace")[:2000] if request.method != "GET" else ""
        url = str(request.url.copy_with(query=None))
        self.calls.append(Call(request.method, url, response.status_code, here, sent))
        return response

    async def _fetch(self, asked: Asked) -> str:
        return await asyncio.to_thread(self._world.fetch, asked)
