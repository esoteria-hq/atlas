"""Resident local `nemo-speech serve` process so dictation keeps its weights warm in memory
(and on Metal on Apple Silicon) instead of booting a cold CLI subprocess for every take."""

import asyncio
import atexit
import io
import logging
import socket
import time
import wave
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import httpx

from atlas import paths
from atlas.local_models import Installed
from atlas.speech_models import LocalModel

logger = logging.getLogger(__name__)

# First-ever launch of the Metal runtime on Apple Silicon compiles the ggml Metal shader library
# (~30-40 s once per binary install); subsequent starts reuse the OS shader cache in ~0.3 s.
_STARTUP_TIMEOUT_S = 60.0
_HEALTH_POLL_S = 0.025
_REQUEST_TIMEOUT_S = 60.0
_STOP_WAIT_S = 2.0


@dataclass(frozen=True)
class _ServerKey:
    executable: Path
    weights: Path
    device: str


def wav_bytes(pcm: bytes, *, rate: int = 16_000) -> bytes:
    """Wrap 16-bit mono PCM in a WAV container in memory."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as audio:
        audio.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        audio.writeframes(pcm)
    return buf.getvalue()


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _executable_stamp(executable: Path) -> tuple[Path, int]:
    try:
        return (executable, executable.stat().st_mtime_ns)
    except OSError:
        return (executable, 0)


class _LocalSpeechServer:
    """Supervises one resident `nemo-speech serve` process keyed by executable, weights and device.

    Falls back to CLI transcription when the installed binary does not implement `serve` (such as
    lightweight test stand-ins). Safe across event-loop restarts in tests.
    """

    def __init__(self) -> None:
        self._loop: asyncio.AbstractEventLoop | None = None
        self._lock: asyncio.Lock | None = None
        self._key: _ServerKey | None = None
        self._process: asyncio.subprocess.Process | None = None
        self._url: str | None = None
        self._http: httpx.AsyncClient | None = None
        self._cli_only: set[tuple[Path, int]] = set()

    def _lock_for_loop(self) -> asyncio.Lock:
        loop = asyncio.get_running_loop()
        if self._loop is not loop:
            # Previous event loop ended (e.g., between tests): drop stale handle synchronously.
            self._terminate_sync()
            self._http = None
            self._url = None
            self._key = None
            self._loop = loop
            self._lock = asyncio.Lock()
        assert self._lock is not None
        return self._lock

    async def ensure(self, installed: Installed, model: LocalModel) -> bool:
        """Start or reuse the resident server for `model`. Returns False when the executable only
        supports the CLI `transcribe` subcommand."""
        stamp = _executable_stamp(installed.executable)
        if stamp in self._cli_only:
            return False
        key = _ServerKey(installed.executable, installed.weights(model), installed.device)
        async with self._lock_for_loop():
            if stamp in self._cli_only:
                return False
            if self._is_live(key):
                return True
            await self._stop_locked()
            return await self._start_locked(key, stamp)

    async def realtime_url(self, installed: Installed, model: LocalModel) -> str | None:
        """WebSocket URL for `nemo-speech serve`'s native realtime ASR endpoint, or None when the
        installed binary is CLI-only."""
        if not await self.ensure(installed, model):
            return None
        url = self._url
        if url is None:
            return None
        ws_base = url.replace("http://", "ws://", 1).replace("https://", "wss://", 1)
        return f"{ws_base}/v1/audio/transcriptions/realtime"

    async def transcribe(
        self,
        installed: Installed,
        model: LocalModel,
        pcm: bytes,
        *,
        language: str | None = None,
    ) -> str | None:
        """Transcribe `pcm` through the warm resident server, or return None if the executable is
        CLI-only and the caller should run `transcribe` directly."""
        payload = wav_bytes(pcm)
        form_data = {"language": language} if language else None
        for attempt in range(2):
            if not await self.ensure(installed, model):
                return None
            http, url = self._http, self._url
            if http is None or url is None:
                return None
            try:
                response = await http.post(
                    f"{url}/v1/audio/transcriptions",
                    data=form_data,
                    files={"file": ("take.wav", payload, "audio/wav")},
                )
            except httpx.HTTPError as error:
                logger.warning(
                    "Local speech server request failed (%s); restarting", type(error).__name__
                )
                await self.close()
                if attempt == 0:
                    continue
                raise RuntimeError(f"Local speech server failed: {error}") from error
            if response.status_code != 200:
                raise RuntimeError(f"Local speech server returned HTTP {response.status_code}")
            body: Any = response.json()
            text: Any = cast(dict[str, Any], body).get("text") if isinstance(body, dict) else None
            if not isinstance(text, str):
                raise RuntimeError("Local speech server returned an unreadable response")
            return text.strip()
        return None

    async def close(self) -> None:
        """Stop the resident server and close its HTTP client."""
        try:
            lock = self._lock_for_loop()
        except RuntimeError:
            self._terminate_sync()
            return
        async with lock:
            await self._stop_locked()

    def terminate_on_exit(self) -> None:
        """Synchronous process cleanup for `atexit`."""
        self._terminate_sync()

    def _is_live(self, key: _ServerKey) -> bool:
        return (
            self._key == key
            and self._process is not None
            and self._process.returncode is None
            and self._url is not None
            and self._http is not None
            and not self._http.is_closed
        )

    async def _start_locked(self, key: _ServerKey, stamp: tuple[Path, int]) -> bool:
        port = _free_port()
        url = f"http://127.0.0.1:{port}"
        process = await asyncio.create_subprocess_exec(
            str(key.executable),
            "serve",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--asr-model",
            str(key.weights),
            "--device",
            key.device,
            "--no-ui",
            env=paths.program_environment(),
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        client = httpx.AsyncClient(
            timeout=httpx.Timeout(_REQUEST_TIMEOUT_S, connect=5.0),
            limits=httpx.Limits(max_connections=4, max_keepalive_connections=2),
        )
        deadline = time.monotonic() + _STARTUP_TIMEOUT_S  # real clock: a timeout
        try:
            while time.monotonic() < deadline:  # real clock: a timeout
                if process.returncode is not None:
                    # Exited before ever serving /health: binary does not support `serve`.
                    self._cli_only.add(stamp)
                    await client.aclose()
                    return False
                try:
                    health = await client.get(f"{url}/health", timeout=0.5)
                    if health.status_code == 200:
                        self._key = key
                        self._process = process
                        self._url = url
                        self._http = client
                        logger.info(
                            "Local speech server ready for %s on %s",
                            key.weights.name,
                            key.device,
                        )
                        return True
                except httpx.HTTPError:
                    pass
                await asyncio.sleep(_HEALTH_POLL_S)  # noqa: TID251 - polls local server readiness
        except BaseException:
            await client.aclose()
            await _kill_process(process)
            raise
        await client.aclose()
        await _kill_process(process)
        logger.warning(
            "Local speech server did not become ready within %.0f s; falling back to CLI",
            _STARTUP_TIMEOUT_S,
        )
        return False

    async def _stop_locked(self) -> None:
        http, self._http = self._http, None
        process, self._process = self._process, None
        self._url = None
        self._key = None
        if http is not None and not http.is_closed:
            with suppress(Exception):
                await http.aclose()
        if process is not None:
            await _kill_process(process)

    def _terminate_sync(self) -> None:
        process, self._process = self._process, None
        if process is not None and process.returncode is None:
            with suppress(ProcessLookupError, OSError):
                process.terminate()


async def _kill_process(process: asyncio.subprocess.Process) -> None:
    if process.returncode is not None:
        return
    with suppress(ProcessLookupError):
        process.terminate()
    try:
        await asyncio.wait_for(process.wait(), _STOP_WAIT_S)
    except TimeoutError:
        with suppress(ProcessLookupError):
            process.kill()
        await process.wait()


_default_server = _LocalSpeechServer()
atexit.register(_default_server.terminate_on_exit)


def default_server() -> _LocalSpeechServer:
    return _default_server
