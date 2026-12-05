"""Where Windows keeps the signed-in account's profile folder, Desktop, Documents and Downloads, as
its known-folder API says (`SHGetKnownFolderPath`): a folder OneDrive backs up, or one the user
moved, is wherever it went, not under the home folder by its English name, and the profile is the
account's own whatever USERPROFILE says."""

import ctypes
import sys
import uuid
from pathlib import Path

# The known-folder ids of the account's profile and the folders Files reads (KnownFolders.h).
_IDS = {
    "profile": "5E6C858F-0E22-4760-9AFE-EA3317B67173",
    "desktop": "B4BFCC3A-DB2C-424C-B029-7FE99A87C641",
    "documents": "FDD39AD0-238F-46AF-ADB4-6C85480369C7",
    "downloads": "374DE290-123F-4565-9164-39C4925E467B",
}


def known(key: str) -> Path | None:
    """Where Windows keeps the folder `key` for this account; None off Windows, for a folder it
    has no id for, or when it can't say."""
    if sys.platform != "win32" or key not in _IDS:
        return None
    folder_id = (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(_IDS[key]).bytes_le)
    found = ctypes.c_wchar_p()
    shell32 = ctypes.windll.shell32
    shell32.SHGetKnownFolderPath.restype = ctypes.c_long
    failed = shell32.SHGetKnownFolderPath(ctypes.byref(folder_id), 0, None, ctypes.byref(found))
    try:
        return None if failed or not found.value else Path(found.value)
    finally:
        ctypes.windll.ole32.CoTaskMemFree(found)
