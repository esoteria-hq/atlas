"""browser.health: where Atlas browses, and why it can't on this computer, for the health line: a
Self-hosted Atlas whose own Chrome can't start (atlas/browsing_place.py's `chrome_cant_start`)."""

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.computer import BrowserPlace, on_the_cloud_computer


class BrowserHealthParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BrowserHealthResult(BaseModel):
    """`why` Atlas's Chrome can't start and `fix`, what the user does about it, in their words,
    with `command`, the one to run for it: Atlas's install command unless another fixes it. All
    null while nothing says it can't. `browser` is where Atlas browses, for what only a cloud
    computer uses, such as browsing through the user's Mac."""

    model_config = ConfigDict(extra="forbid")
    why: str | None
    fix: str | None
    command: str | None
    browser: BrowserPlace = Field(default="cloud_computer", exclude_if=on_the_cloud_computer)
