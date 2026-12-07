"""browser.health: where Atlas browses, and why it can't on this computer, for the health line: a
Self-hosted Atlas whose own Chrome can't start (atlas/browsing_place.py's `chrome_cant_start`)."""

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.computer import BrowserPlace, on_the_cloud_computer


class BrowserHealthParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BrowserHealthResult(BaseModel):
    """`why` Atlas's Chrome can't start and `fix`, what the user does about it, in their words,
    with `command`, the one to run for it: Atlas's install command unless another fixes it. All
    null while nothing says it can't."""

    model_config = ConfigDict(extra="forbid")
    why: str | None
    fix: str | None
    command: str | None
    browser: BrowserPlace = Field(
        default="cloud_computer",
        exclude_if=on_the_cloud_computer,
        description="Where Atlas browses, before any chat asks: atlas_chrome, its own Chrome on "
        "the user's computer; none, no browser at all; left out for its cloud computer, as an "
        "engine from before this field leaves it out too.",
    )
