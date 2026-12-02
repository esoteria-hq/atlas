"""The Stop each coding job of a stopped task owes where it runs (`store.coding_jobs.stops_due`),
sent straight through its own driver: on the cloud computer `/coding/cancel` as the task it runs as,
which needs no claim of that stopped task (`cloud_computer_coding`), and on the user's Mac
`coding.stop` to the Device it runs on. Every way a task stops leaves its jobs owing one: the
chat's Stop, the task's Stop, a launch the user stopped while it waited, and a task the engine
stops itself (recovery, a brief past its time, a deleted chat). The presses send them at once; the
upkeep pass sends what is left each time it runs. A deleted chat's job on a Mac keeps its Stop
after its row is gone (`owed_mac_coding_stops`), since that Mac may be away. A cloud computer
asleep, a Mac away or a send that fails is tried on the next pass, and never wakes the cloud
computer: a job can't run on a sleeping one."""

import logging
import sqlite3

from atlas.api.contracts.mac_coding_jobs import CodingStopParams
from atlas.api.mac_coding_jobs import COMMANDS, STOP_S
from atlas.coding_agent_kinds import MAC
from atlas.devices.devices import Devices, NotAnswered, Refused
from atlas.integrations.cloud_computer import Asker, CloudComputer, CloudComputerError
from atlas.integrations.cloud_computer_config import whole_cloud_computer
from atlas.integrations.coding_agents import driver
from atlas.store import coding_jobs, owed_mac_coding_stops, tasks
from atlas.store.coding_jobs import Job

logger = logging.getLogger(__name__)

# The jobs whose Stop is on its way now: a press and the upkeep pass both send, and the Mac may
# take its time, so another send waits for this one to land or fail rather than ask again.
_SENDING: set[str] = set()


async def send(
    database: sqlite3.Connection,
    computer: CloudComputer | None,
    devices: Devices | None,
    now: float,
) -> None:
    """Send each Stop owed where it can go now: to the cloud computer when there is one, to a
    Mac when the Devices are given; never one already on its way from another send. Never raises
    for one job."""
    for job in coding_jobs.stops_due(database, now=now):
        if job.job_id in _SENDING:
            continue
        _SENDING.add(job.job_id)
        try:
            landed = (
                await _on_the_mac(devices, job.job_id, job.device_id)
                if job.place == MAC
                else await _on_the_cloud_computer(database, computer, job)
            )
        except Exception:
            logger.exception("sending the Stop of coding job %s failed", job.job_id)
            continue
        finally:
            _SENDING.discard(job.job_id)
        if landed:
            coding_jobs.stop_sent(database, job.job_id)
    for owed in owed_mac_coding_stops.due(database, now=now) if devices else []:
        if owed.job_id in _SENDING:
            continue
        _SENDING.add(owed.job_id)
        try:
            landed = await _on_the_mac(devices, owed.job_id, owed.device_id)
        except Exception:
            logger.exception("sending the Stop of coding job %s failed", owed.job_id)
            continue
        finally:
            _SENDING.discard(owed.job_id)
        if landed:
            owed_mac_coding_stops.landed(database, owed.job_id)


async def _on_the_cloud_computer(
    database: sqlite3.Connection, computer: CloudComputer | None, job: Job
) -> bool:
    """Whether the cloud computer ended the job (or has no such job); never asked of Atlas's
    Chrome, which runs no coding jobs."""
    whole = whole_cloud_computer(computer)
    if whole is None:
        return False
    agent, task = driver(job.agent, whole), tasks.find(database, job.runs_as)
    if agent is None or task is None:
        return True
    asker = Asker(task.session_id, task.trigger, task.id, task.epoch)
    try:
        await agent.cancel_if_awake(job.job_id, asker)
    except CloudComputerError:
        return False
    return True


async def _on_the_mac(devices: Devices | None, job_id: str, device_id: str | None) -> bool:
    """Whether the job's Mac ended it (or no longer has it)."""
    if devices is None:
        return False
    try:
        await devices.ask(
            COMMANDS,
            "coding.stop",
            CodingStopParams(job_id=job_id).model_dump(),
            within_s=STOP_S,
            device_id=device_id,
            any_switch=True,
        )
    except Refused as refused:
        return refused.code == "not_found"
    except NotAnswered:
        return False
    return True
