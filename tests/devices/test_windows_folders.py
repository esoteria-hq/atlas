"""Where Windows keeps the account's Desktop, Documents and Downloads, as its known-folder API says:
the same place the account's User Shell Folders record, so a folder OneDrive or the user moved is
followed."""

import os
import sys
from pathlib import Path

import pytest

from atlas.devices import windows_folders

# Each folder's value in the account's User Shell Folders.
_RECORDED = {
    "desktop": "Desktop",
    "documents": "Personal",
    "downloads": "{374DE290-123F-4565-9164-39C4925E467B}",
}


@pytest.mark.skipif(sys.platform != "win32", reason="Windows's own known folders")
@pytest.mark.parametrize("key", list(_RECORDED))
def test_windows_says_where_it_keeps_each_folder_as_the_account_records_it(key: str) -> None:
    assert sys.platform == "win32"
    import winreg

    with winreg.OpenKey(
        winreg.HKEY_CURRENT_USER,
        r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders",
    ) as folders:
        recorded, _ = winreg.QueryValueEx(folders, _RECORDED[key])

    assert windows_folders.known(key) == Path(os.path.expandvars(recorded))


def test_off_windows_or_for_another_folder_it_says_nothing() -> None:
    assert windows_folders.known("pictures") is None
    if sys.platform != "win32":
        assert windows_folders.known("documents") is None
