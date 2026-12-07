"""A file on the user's Mac read through the engine: the RPC descriptor."""

from atlas.api.contracts.mac_file_reads import MacFileReadParams, MacFileReadResult
from atlas.api.contracts.registry_types import MethodContract

MAC_FILE_READ = MethodContract(
    "mac_file.read",
    MacFileReadParams,
    MacFileReadResult,
    "Up to 1 MiB of a file on the user's Mac from an offset, base64, asked of the Mac that has"
    " it over its device line (`files.read`): for the website, whose window has no Mac to read"
    " from. Refused with the Mac's own words, or when no Mac with Files on is awake.",
)

MAC_FILE_READ_METHODS = (MAC_FILE_READ,)
