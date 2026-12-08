"""Send `commands.stop` to the user's computer for each stopped background Mac shell job."""

import logging
import sqlite3

from atlas.devices.devices import Devices, NotAnswered, Refused
from atlas.store import mac_shell_jobs

logger = logging.getLogger(__name__)

_CONNECTOR = "mac_commands"
_STOP_S = 15.0
_SENDING: set[str] = set()


async def send(database: sqlite3.Connection, devices: Devices | None) -> None:
    """Send each owed `commands.stop` to its computer, skipping any already in flight. Never
    raises for one job."""
    if devices is None:
        return
    for job in mac_shell_jobs.stops_due(database):
        if job.job_id in _SENDING:
            continue
        _SENDING.add(job.job_id)
        try:
            landed = await _stop_on_device(devices, job.job_id, job.device_id)
        except Exception:
            logger.exception("sending commands.stop for job %s failed", job.job_id)
            continue
        finally:
            _SENDING.discard(job.job_id)
        if landed:
            mac_shell_jobs.stop_sent(database, job.job_id)


async def _stop_on_device(devices: Devices, job_id: str, device_id: str) -> bool:
    try:
        await devices.ask(
            _CONNECTOR,
            "commands.stop",
            {"job_id": job_id},
            within_s=_STOP_S,
            device_id=device_id,
            any_switch=True,
        )
    except Refused as refused:
        return refused.code == "not_found"
    except NotAnswered:
        return False
    return True
