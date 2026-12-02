"""Run an ASGI app on a Unix socket in a background thread, the way a profile runs on the server."""

import tempfile
import threading
import time
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

import uvicorn
from starlette.types import ASGIApp

from tests.waits import HANG_GUARD


@contextmanager
def short_dir() -> Generator[Path]:
    """A directory with a short path: a Unix socket path must fit in about 100 bytes."""
    with tempfile.TemporaryDirectory(dir="/tmp" if Path("/tmp").is_dir() else None) as d:
        yield Path(d)


@contextmanager
def serve_on_socket(app: ASGIApp, socket: Path) -> Generator[None]:
    socket.parent.mkdir(parents=True, exist_ok=True)
    server = uvicorn.Server(uvicorn.Config(app, uds=str(socket), lifespan="off", log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + HANG_GUARD
    while not server.started:
        if time.monotonic() > deadline or not thread.is_alive():
            raise RuntimeError(f"nothing listening on {socket}")
        time.sleep(0.01)
    try:
        yield
    finally:
        server.should_exit = True
        thread.join(timeout=HANG_GUARD)
