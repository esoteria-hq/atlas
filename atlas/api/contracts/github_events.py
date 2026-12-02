"""The answer to a GitHub App webhook delivery at the profile's HTTP boundary."""

from pydantic import BaseModel, ConfigDict


class GitHubEventReceipt(BaseModel):
    """Whether a signed delivery was kept (`accepted`), and whether it had been already."""

    model_config = ConfigDict(extra="forbid")
    accepted: bool
    duplicate: bool
