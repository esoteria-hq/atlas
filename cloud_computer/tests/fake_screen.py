"""A pretend virtual screen: an RFB server on a Unix socket, as Xvnc runs with `-SecurityTypes
None`. It shakes hands, sends one framebuffer update, and keeps every byte the viewer sent after
the handshake (`received`), so a test can see which messages reached the screen."""

import asyncio
import struct
import tempfile
import threading
from pathlib import Path

HANDSHAKE_FROM_VIEWER = b"RFB 003.008\n" + b"\x01" + b"\x01"  # version, security None, shared
SERVER_INIT = struct.pack(">HH", 1920, 1200) + bytes(16) + struct.pack(">I", 5) + b"atlas"
# FramebufferUpdate: type 0, padding, one rectangle at 0,0 of 1x1, raw encoding, one pixel.
FRAME = b"\x00\x00" + struct.pack(">H", 1) + struct.pack(">HHHHi", 0, 0, 1, 1, 0) + bytes(4)


class FakeScreen:
    def __init__(self) -> None:
        # A Unix socket's path must be short; a test's own folder can be too long on a Mac.
        self.socket = Path(tempfile.mkdtemp(dir="/tmp")) / "screen.sock"
        self.received = bytearray()
        self.viewers = 0
        self._loop = asyncio.new_event_loop()
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> "FakeScreen":
        self._thread.start()
        self._ready.wait(5)
        return self

    def stop(self) -> None:
        self._loop.call_soon_threadsafe(self._loop.stop)

    def _run(self) -> None:
        asyncio.set_event_loop(self._loop)
        server = self._loop.run_until_complete(
            asyncio.start_unix_server(self._viewer, str(self.socket))
        )
        self._ready.set()
        self._loop.run_forever()
        server.close()

    async def _viewer(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.viewers += 1
        writer.write(b"RFB 003.008\n")
        await reader.readexactly(12)
        writer.write(b"\x01\x01")  # one security type: None
        await reader.readexactly(1)
        writer.write(struct.pack(">I", 0))  # security result: OK
        await reader.readexactly(1)  # ClientInit
        writer.write(SERVER_INIT + FRAME)
        await writer.drain()
        while chunk := await reader.read(4096):
            self.received += chunk
        writer.close()
