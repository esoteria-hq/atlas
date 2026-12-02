"""What the server answers a desktop that sent it its log (Help, Send logs to Esoteria)."""

from pydantic import BaseModel, ConfigDict


class DesktopLogsReceipt(BaseModel):
    """The kept upload's name on the server, without its `.log.gz`."""

    model_config = ConfigDict(extra="forbid")

    id: str
