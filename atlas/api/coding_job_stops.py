"""The Stop each coding job of a stopped task owes, sent through its own driver."""

import logging
import sqlite3
from typing import Any

from atlas.api.contracts.mac_coding_jobs import CodingStopParams
from atlas.api.mac_coding_jobs import COMMANDS, STOP_S
from atlas.coding_agent_kinds import MAC
from atlas.coding_job_results import Result, from_the_mac
from atlas.devices.devices import Devices, NotAnswered, Refused
from atlas.integrations.cloud_computer import Asker, CloudComputer, CloudComputerError
from atlas.integrations.cloud_computer_config import cloud_computer_configured, whole_cloud_computer
from atlas.integrations.coding_agents import driver
from atlas.store import coding_jobs, owed_mac_coding_stops, tasks
from atlas.store.coding_jobs import Job

logger = logging.getLogger(__name__)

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
                (await _on_the_mac(devices, job.job_id, job.device_id))[0]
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
            landed, answer = await _on_the_mac(devices, owed.job_id, owed.device_id)
        except Exception:
            logger.exception("sending the Stop of coding job %s failed", owed.job_id)
            continue
        finally:
            _SENDING.discard(owed.job_id)
        if landed:
            owed_mac_coding_stops.landed(database, owed.job_id)
            job = coding_jobs.find(database, owed.job_id)
            if job is not None and job.result is None:
                result = (
                    from_the_mac(job.agent, answer, cloud_computer=cloud_computer_configured())
                    if answer is not None
                    else Result("stopped", branch=job.work_branch)
                )
                coding_jobs.observed(database, job.job_id, result, now=now)


async def _on_the_cloud_computer(
    database: sqlite3.Connection, computer: CloudComputer | None, job: Job
) -> bool:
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


async def _on_the_mac(
    devices: Devices | None, job_id: str, device_id: str | None
) -> tuple[bool, dict[str, Any] | None]:
    if devices is None:
        return False, None
    try:
        answered = await devices.ask(
            COMMANDS,
            "coding.stop",
            CodingStopParams(job_id=job_id).model_dump(),
            within_s=STOP_S,
            device_id=device_id,
            any_switch=True,
        )
    except Refused as refused:
        return refused.code == "not_found", None
    except NotAnswered:
        return False, None
    return True, answered.result
