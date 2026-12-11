"""What the user's desktops sent their server for the developer to read: the crash reports
`atlas.api.desktop_uploads` keeps, and the logs an older Atlas kept when the user sent them."""

from pathlib import Path

from atlas import paths
from atlas.store.forgetting import Phase, Step


def forget() -> None:
    for folder in (
        paths.desktop_crashes_dir(),
        paths.desktop_logs_dir(),
        paths.feedback_diagnostics_dir(),
    ):
        _empty(folder)


def _empty(folder: Path) -> None:
    if not folder.is_dir():
        return
    for each in folder.iterdir():
        if each.is_file() or each.is_symlink():
            each.unlink(missing_ok=True)


FORGETTING = (Step("desktop crash reports and logs", Phase.AFTER_THE_SESSIONS, lambda _: forget()),)
