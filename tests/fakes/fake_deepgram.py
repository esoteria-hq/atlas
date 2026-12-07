"""A local stand-in for Deepgram's v1 Listen socket that records what it was sent."""

import json
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

from websockets.asyncio.server import ServerConnection, serve


@dataclass
class FakeDeepgram:
    """Answers each connection with `script` once the client sends CloseStream, then hangs up.

    `script` holds Results frames as (transcript, is_final), or (transcript, is_final, ends) with
    its last word ending `ends` seconds into the stream. Set `hang_on_close` to never answer,
    or `drop_after_audio` to send the script and fail the socket after that many audio frames.
    """

    script: list[tuple[str, bool] | tuple[str, bool, float]] = field(
        default_factory=list[tuple[str, bool] | tuple[str, bool, float]]
    )
    hang_on_close: bool = False
    drop_after_audio: int | None = None
    url: str = ""
    paths: list[str] = field(default_factory=list[str])
    headers: list[dict[str, str]] = field(default_factory=list[dict[str, str]])
    audio: list[bytes] = field(default_factory=list[bytes])
    controls: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])
    connections: list[ServerConnection] = field(default_factory=list[ServerConnection])

    async def send_results(self, connection: ServerConnection) -> None:
        for transcript, is_final, *ends in self.script:
            await connection.send(results_frame(transcript, is_final, *ends))

    async def handle(self, connection: ServerConnection) -> None:
        self.connections.append(connection)
        request = connection.request
        assert request is not None
        self.paths.append(request.path)
        self.headers.append({name.lower(): value for name, value in request.headers.raw_items()})
        async for message in connection:
            if isinstance(message, bytes):
                self.audio.append(message)
                if len(self.audio) == self.drop_after_audio:
                    await self.send_results(connection)
                    await connection.close(code=1011, reason="internal error")
                    return
                continue
            control = json.loads(message)
            self.controls.append(control)
            if control.get("type") == "CloseStream" and not self.hang_on_close:
                await self.send_results(connection)
                await connection.close()
                return


def results_frame(transcript: str, is_final: bool, ends: float | None = None) -> str:
    """One Results frame; with `ends`, its words, the last ending `ends` s into the stream."""
    alternative: dict[str, Any] = {"transcript": transcript, "confidence": 0.99}
    if ends is not None:
        words = transcript.split()
        alternative["words"] = [
            {
                "word": word,
                "start": ends - 0.3 * (len(words) - at),
                "end": ends - 0.3 * (len(words) - at - 1),
            }
            for at, word in enumerate(words)
        ]
    return json.dumps(
        {
            "type": "Results",
            "is_final": is_final,
            "speech_final": is_final,
            "channel": {"alternatives": [alternative]},
        }
    )


@asynccontextmanager
async def running(fake: FakeDeepgram) -> AsyncGenerator[FakeDeepgram]:
    async with serve(fake.handle, "127.0.0.1", 0) as server:
        port = next(iter(server.sockets)).getsockname()[1]
        fake.url = f"ws://127.0.0.1:{port}/v1/listen"
        yield fake
