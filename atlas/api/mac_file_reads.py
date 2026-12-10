"""`mac_file.read`: a file on the user's Mac read through the engine for the website's file cards
and previews, asked of the Mac over its device line (`files.read`) as the Mac file tools ask. A
screenshot or recording a coding job saved on a computer with no Files (a Linux app's) is asked of
that computer, which answers for what the job saved alone (`coding.artifact`)."""

from __future__ import annotations

import posixpath
from typing import TYPE_CHECKING

from atlas.api import mac_coding_jobs
from atlas.api.contracts.mac_file_reads import MacFileReadParams, MacFileReadResult
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.coding_agent_kinds import MAC
from atlas.devices.devices import NotAnswered, Refused
from atlas.store import coding_jobs
from atlas.tools.sent_mac_files import IN_A_JOB

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection

# A Mac downloading a file from iCloud first takes up to a minute (`atlas.tools.mac_file_bytes`).
_CHUNK_WITHIN_S = 120


async def read(connection: RpcConnection, params: MacFileReadParams) -> MacFileReadResult:
    chunk = {"path": params.path, "fingerprint": params.fingerprint, "offset": params.offset}
    in_a_job = IN_A_JOB.search(params.path)
    job = coding_jobs.find(connection.database, in_a_job.group(1)) if in_a_job else None
    try:
        if job is not None and job.place == MAC:
            target_id = params.device_id or job.device_id
            mac_files_on = job.platform in (None, "macos") and any(
                device.device_id == target_id
                for device in connection.devices.switched_on("mac_files")
            )
            if mac_files_on:
                answered = await connection.devices.ask(
                    "mac_files",
                    "files.read",
                    chunk,
                    within_s=_CHUNK_WITHIN_S,
                    device_id=params.device_id,
                    changes=False,
                )
            else:
                answered = await connection.devices.ask(
                    mac_coding_jobs.COMMANDS,
                    "coding.artifact",
                    chunk,
                    within_s=_CHUNK_WITHIN_S,
                    device_id=job.device_id,
                    changes=False,
                )
        else:
            answered = await connection.devices.ask(
                "mac_files",
                "files.read",
                chunk,
                within_s=_CHUNK_WITHIN_S,
                device_id=params.device_id,
                changes=False,
            )
    except (Refused, NotAnswered) as failed:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(failed)) from failed
    found = answered.result
    path = str(found["path"])
    return MacFileReadResult(
        name=posixpath.basename(path) or path,
        folder=posixpath.dirname(path),
        size=int(found["size"]),
        data=str(found["data"]),
        end=bool(found["end"]),
        fingerprint=str(found["fingerprint"]),
        device_id=answered.device_id,
        device_name=answered.device_name,
    )


MAC_FILE_READ_ANSWERS = (
    rpc(
        "mac_file.read",
        read,
        (
            "Up to 1 MiB of a file on the user's Mac from an offset, base64, asked of the Mac"
            " that has it over its device line (`files.read`): for the website, whose window"
            " has no Mac to read from. Refused with the Mac's own words, or when no Mac with"
            " Files on is awake."
        ),
    ),
)
