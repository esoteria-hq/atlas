"""Conservative Linux process-tree drain evidence for supported retained graphical apps."""

import asyncio
from pathlib import Path


def _sample(pids: set[int]) -> dict[int, tuple[str, ...]] | None:
    observed: dict[int, tuple[str, ...]] = {}
    pending = list(pids)
    try:
        while pending:
            pid = pending.pop()
            if pid in observed:
                continue
            root = Path("/proc") / str(pid)
            stat = (root / "stat").read_text().rsplit(")", 1)[1].split()
            if stat[0] not in {"S", "I"}:
                return None
            io = dict(line.split(":", 1) for line in (root / "io").read_text().splitlines())
            observed[pid] = (stat[11], stat[12], stat[19], io["read_bytes"], io["write_bytes"])
            for thread in (root / "task").iterdir():
                pending.extend(int(child) for child in (thread / "children").read_text().split())
    except (OSError, ValueError, KeyError, IndexError):
        return None
    return observed


async def drained(pids: set[int]) -> bool:
    """Unknown, runnable or changing CPU/disk activity holds awake; liveness alone grants none.

    File-manager transfers and terminal sessions are excluded by the caller. Admission/input
    generations still cancel preparation after this bounded one-second observation.
    """
    if not pids:
        return True
    before = await asyncio.to_thread(_sample, pids)
    if before is None:
        return False
    await asyncio.sleep(1)
    return before == await asyncio.to_thread(_sample, pids)
