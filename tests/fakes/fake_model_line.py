"""A Responses API server on a real local socket, for what a scripted HTTP transport can't show:
which calls share a connection, and what a server does with it after an answer."""

import asyncio
import itertools
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass, field

from tests.fakes.fake_openai_stream import Reply, ResponseStream, SseStream, Usage


@dataclass
class ModelLine:
    """`calls` holds, for each request read whole, the number of the connection it came on. After
    each answer's completed event comes `after`, then the end of the body once `ended` is set."""

    after: bytes = b""
    ended: asyncio.Event = field(default_factory=asyncio.Event)
    port: int = 0
    calls: list[int] = field(default_factory=list[int])
    lines: list[asyncio.StreamWriter] = field(default_factory=list[asyncio.StreamWriter])

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/v1"

    async def serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.lines.append(writer)
        mine = len(self.lines)
        with suppress(asyncio.IncompleteReadError, ConnectionError):
            while True:
                head = (await reader.readuntil(b"\r\n\r\n")).decode().lower()
                (length,) = (
                    int(line.partition(":")[2])
                    for line in head.split("\r\n")
                    if line.startswith("content-length:")
                )
                await reader.readexactly(length)
                self.calls.append(mine)
                await self._answer(writer)
        writer.close()

    async def _answer(self, writer: asyncio.StreamWriter) -> None:
        writer.write(
            b"HTTP/1.1 200 OK\r\ncontent-type: text/event-stream\r\n"
            b"transfer-encoding: chunked\r\n\r\n"
        )
        reply = Reply(("Acme renews first.",), Usage())
        events = ResponseStream({"model": "gpt-6-luna"}, reply, itertools.count(1), None).events()
        async for chunk in SseStream(events, None, None):
            self._chunk(writer, chunk)
        if self.after:
            self._chunk(writer, self.after)
        await writer.drain()
        await self.ended.wait()
        self._chunk(writer, b"")
        await writer.drain()

    def _chunk(self, writer: asyncio.StreamWriter, data: bytes) -> None:
        writer.write(b"%x\r\n%s\r\n" % (len(data), data))


@asynccontextmanager
async def model_line(
    *, after: bytes = b"", holds_the_end: bool = False
) -> AsyncGenerator[ModelLine]:
    line = ModelLine(after)
    if not holds_the_end:
        line.ended.set()
    server = await asyncio.start_server(line.serve, "127.0.0.1", 0)
    line.port = server.sockets[0].getsockname()[1]
    try:
        yield line
    finally:
        line.ended.set()
        server.close()
        for writer in line.lines:
            writer.close()
