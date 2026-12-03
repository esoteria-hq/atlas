"""Storage accounting and reserve admission; the provisioned bounded disk (mounted at
`/data/projects`, its historical name) has a kernel byte cap."""

import contextlib
import json
import os
import shutil
from pathlib import Path

from cloud_computer.files import FileRefusal

CAPACITY = Path("/data/project-capacity")


class Storage:
    def __init__(self, data: Path) -> None:
        self.data = data
        self.policy_file = data / "capability-limits.json"
        self.project_bytes = int(CAPACITY.read_text()) if CAPACITY.exists() else 10 * 1024**3
        self.free_bytes = 1024**3
        self.refresh()

    def refresh(self) -> None:
        if self.policy_file.exists():
            policy = json.loads(self.policy_file.read_text())
            self.project_bytes, self.free_bytes = policy["project_bytes"], policy["free_bytes"]

    def configure(self, project_bytes: int, free_bytes: int) -> None:
        if CAPACITY.exists() and int(CAPACITY.read_text()) != project_bytes:
            raise FileRefusal(
                "Storage capacity differs from the provisioned disk. Capacity cha"
                "nges require offline maintenance; files remain."
            )
        policy = {"project_bytes": project_bytes, "free_bytes": free_bytes}
        temporary = self.policy_file.with_suffix(".next")
        temporary.write_text(json.dumps(policy))
        # Only a cloud computer sets one; Windows has no `grp`, and Atlas's Chrome imports this.
        import grp

        with contextlib.suppress(KeyError):
            os.chown(temporary, -1, grp.getgrnam("cc-shared").gr_gid)
        os.chmod(temporary, 0o640)
        temporary.replace(self.policy_file)
        self.refresh()

    def used(self) -> int:
        total = 0
        for parent, folders, files in os.walk(self.data / "projects", followlinks=False):
            folders[:] = [name for name in folders if not (Path(parent) / name).is_symlink()]
            for name in files:
                with contextlib.suppress(FileNotFoundError):
                    total += (Path(parent) / name).lstat().st_size
        return total

    def admit(self, size: int = 0) -> None:
        self.refresh()
        if shutil.disk_usage(self.data).free - size < self.free_bytes:
            raise FileRefusal(
                "Cloud storage is full or at its free-space reserve. Saved files remain."
            )
        project_root = self.data / "projects"
        if project_root.exists() and shutil.disk_usage(project_root).free - size < self.free_bytes:
            raise FileRefusal("Cloud file storage reached its reserve. Saved files remain.")
