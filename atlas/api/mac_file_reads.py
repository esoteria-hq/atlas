"""`mac_file.read`: a file on the user's Mac read through the engine for the website's file cards
and previews, asked of the Mac over its device line (`files.read`) as the Mac file tools ask."""

from __future__ import annotations

import posixpath
from typing import TYPE_CHECKING

from atlas.api.contracts.mac_file_reads import MacFileReadParams, MacFileReadResult
from atlas.api.contracts.registry_mac_file_reads import MAC_FILE_READ
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import answered_by
from atlas.api.rpc_errors import RpcError
from atlas.devices.devices import NotAnswered, Refused

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection

# A Mac downloading a file from iCloud first takes up to a minute (`atlas.tools.mac_file_bytes`).
_CHUNK_WITHIN_S = 120


async def read(connection: RpcConnection, params: MacFileReadParams) -> MacFileReadResult:
    try:
        answered = await connection.devices.ask(
            "mac_files",
            "files.read",
            {"path": params.path, "fingerprint": params.fingerprint, "offset": params.offset},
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


MAC_FILE_READ_ANSWERS = (answered_by(MAC_FILE_READ, read),)
