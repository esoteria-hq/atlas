"""What the server answers a desktop that sent it a crash report."""

from pydantic import BaseModel, ConfigDict


class DesktopCrashReceipt(BaseModel):
    """The kept report's name on the server, without its `.dmp`."""

    model_config = ConfigDict(extra="forbid")

    id: str
