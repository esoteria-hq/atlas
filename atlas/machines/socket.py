"""The broker's Unix socket: any local user may connect, and the kernel says who did (peer
credentials, never the request), so root and each profile's own Linux user (`atlas-<name>`) are
answered and anyone else refused. One JSON line in, one JSON line out (Old Atlas's
sandbox-broker pattern, `docs/old-atlas.md`)."""

import asyncio
import contextlib
import json
import logging
import os
import pwd
import socket
import struct
import sys
from collections.abc import Awaitable, Callable, Collection
from pathlib import Path
from typing import Any, cast

from atlas.machines.broker import Caller

logger = logging.getLogger(__name__)

_REFUSED = "Only root and Atlas's profiles may use the machine broker."
type Answer = Callable[[Caller, dict[str, Any]], Awaitable[dict[str, Any]]]
_LONGEST_REQUEST = 4 * 1024 * 1024
# Users named like a profile that aren't one (infra/server/provision-ec2.sh makes them).
_NOT_PROFILES = frozenset({"atlas-gateway"})


def caller_named(user: str) -> Caller | None:
    """The caller a Linux user is: root, a profile (`atlas-<name>`), or None for anyone else,
    the gateway's own user included."""
    if user == "root":
        return Caller(profile=None)
    if user in _NOT_PROFILES:
        return None
    name = user.removeprefix("atlas-")
    return Caller(profile=name) if name and name != user else None


async def serve_broker(
    answer: Answer, path: Path, *, refused: str = _REFUSED, waits: Collection[str] = ()
) -> asyncio.Server:
    """Answer requests with `answer`, told who asked, on a socket at `path` open to every local
    user (the machine broker's, and the route broker's with its own `refused` words). A request
    whose op is in `waits` waits for news as long as it takes, so it is dropped (its answer
    cancelled) when its asker hangs up; any other runs to its end, an asker gone or not."""

    async def serve(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            caller = _caller(cast(socket.socket, writer.get_extra_info("socket")))
            async with asyncio.timeout(30):
                line = await reader.readline()
            replying = asyncio.ensure_future(reply_to(caller, line))
            if _op(line) in waits and not await _answered_first(replying, reader):
                return
            try:
                reply = await replying
            except Exception as error:  # noqa: BLE001 - the asker hears why (AWS's ClientError)
                logger.warning("a broker request failed: %s", error)
                reply = {"error": str(error)}
            writer.write(json.dumps(reply).encode() + b"\n")
            await writer.drain()
        except (OSError, ValueError) as error:  # the connection, or a line over the limit
            logger.warning("a broker request failed: %s", error)
        finally:
            writer.close()
            with contextlib.suppress(OSError):
                await writer.wait_closed()

    async def reply_to(caller: Caller | None, line: bytes) -> dict[str, Any]:
        if caller is None:
            return {"error": refused}
        if caller.profile is not None and len(line) > 64 * 1024:
            raise ValueError("Profile requests are limited to 64 KiB")
        request: object = json.loads(line) if line else None
        if not isinstance(request, dict):
            return {"error": "Send one JSON object on one line."}
        return await answer(caller, cast(dict[str, Any], request))

    await asyncio.to_thread(path.unlink, missing_ok=True)
    server = await asyncio.start_unix_server(serve, path=str(path), limit=_LONGEST_REQUEST)
    os.chmod(path, 0o666)
    return server


async def _answered_first(
    replying: asyncio.Future[dict[str, Any]], reader: asyncio.StreamReader
) -> bool:
    """Whether `replying` ended before its asker hung up (one line in, so anything more read is
    the end); else it is cancelled."""
    hung_up = asyncio.ensure_future(reader.read(1))
    try:
        await asyncio.wait({replying, hung_up}, return_when=asyncio.FIRST_COMPLETED)
    except asyncio.CancelledError:
        replying.cancel()  # the broker is stopping
        raise
    finally:
        hung_up.cancel()
    if replying.done():
        return True
    replying.cancel()
    await asyncio.gather(replying, return_exceptions=True)
    return False


def _op(line: bytes) -> object:
    """The op `line` asks for; None when it isn't a JSON object."""
    try:
        request: object = json.loads(line)
    except ValueError:
        return None
    return cast(dict[str, object], request).get("op") if isinstance(request, dict) else None


def _caller(connection: socket.socket) -> Caller | None:
    try:
        return caller_named(pwd.getpwuid(_peer_uid(connection)).pw_name)
    except KeyError:
        return None


def _peer_uid(connection: socket.socket) -> int:
    if sys.platform == "linux":
        credentials = connection.getsockopt(
            socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i")
        )
        return struct.unpack("3i", credentials)[1]
    # macOS, in development: LOCAL_PEERCRED (level SOL_LOCAL, 0) gives a struct xucred, whose
    # uid follows its version.
    credentials = connection.getsockopt(0, 1, 76)
    return struct.unpack_from("2I", credentials)[1]
