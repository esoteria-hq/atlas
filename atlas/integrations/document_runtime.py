"""Bounded engine-side document creation in a disposable process; no arbitrary script execution."""

import asyncio
import base64
import fcntl
import json
import os
import signal
import sys
from collections.abc import Mapping
from contextlib import suppress

from atlas import config, paths
from atlas.document_models import DocumentSpec, Generated


async def generate(
    spec: DocumentSpec, source: bytes = b"", pictures: Mapping[int, bytes] | None = None
) -> Generated:
    """Only one document worker runs within the Profile memory ceiling; Stop cancels the wait.
    `pictures` holds the bytes of each slide's picture by the slide's place in `spec.slides`."""
    lock = paths.document_worker_lock()
    lock.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    descriptor = os.open(lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        while True:
            try:
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                await asyncio.sleep(0.05)  # noqa: TID251 - waits on a file lock another process holds
        return await _generate(spec, source, pictures or {})
    finally:
        os.close(descriptor)


async def _generate(spec: DocumentSpec, source: bytes, pictures: Mapping[int, bytes]) -> Generated:
    """Kill the entire worker group on timeout or cancellation; accept only validated output."""
    policy = config.file_reading_settings()
    payload = json.dumps(
        {
            # Only what was given, so the worker reads the spec as it was asked for: a deck refuses
            # a font_size given, the default too, never one filled in.
            "spec": spec.model_dump(exclude_unset=True),
            "source": base64.b64encode(source).decode(),
            "pictures": {str(n): base64.b64encode(each).decode() for n, each in pictures.items()},
            "limits": vars(policy),
        }
    ).encode()
    if len(payload) > policy.input_mb * 1024 * 1024 * 2:
        raise ValueError("The document request exceeds its input limit.")
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "atlas.integrations.document_worker",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        start_new_session=True,
        env=paths.program_environment(),
    )
    try:
        stdout, _ = await asyncio.wait_for(
            process.communicate(payload), timeout=max(60, policy.timeout_seconds)
        )
        if process.returncode:
            raise ValueError("The document worker stopped before finishing.")
        result = json.loads(stdout)
        if "error" in result:
            raise ValueError(result["error"])
        return Generated.model_validate(result)
    except TimeoutError as error:
        raise ValueError("Document generation exceeded its time limit.") from error
    finally:
        with suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
        await process.wait()
