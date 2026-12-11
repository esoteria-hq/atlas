"""The gateway registry as root edits it: one locked read-modify-write at a time (profilectl and
the route broker share the lock), written atomically so the gateway never reads half a file."""

import fcntl
import grp
import json
import os
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, cast


@contextmanager
def editing(
    path: Path, lock: Path, *, group: str | None = "atlas-gateway"
) -> Generator[dict[str, Any]]:
    """The registry to change in place; written back when the block ends without raising.
    `group` owns the written file (the gateway reads it); None leaves ownership alone (tests)."""
    descriptor = os.open(lock, os.O_WRONLY | os.O_CREAT, 0o600)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        try:
            document = cast(dict[str, Any], json.loads(path.read_text()))
        except FileNotFoundError:
            document = {}
        document.setdefault("profiles", {})
        yield document
        staged = path.with_name(path.name + ".next")
        staged_descriptor = os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o640)
        with os.fdopen(staged_descriptor, "w") as file:
            # Root and the gateway read it, whatever umask the broker runs under.
            os.fchmod(file.fileno(), 0o640)
            if group is not None:
                os.fchown(file.fileno(), 0, grp.getgrnam(group).gr_gid)
            json.dump(document, file, indent=2, sort_keys=True)
            file.flush()
            os.fsync(file.fileno())
        os.replace(staged, path)
    finally:
        os.close(descriptor)
