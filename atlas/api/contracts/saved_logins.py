"""The saved-login row on the wire (GLOSSARY: Saved-login row): a chat's `browser_fill` filling a
login from the Vault, or `password_manager` having a manager fill one, shows a row with the page's
site, the login and its username, Filling… then Filled or Failed. A Vault login on a website it
isn't saved for asks first ("Also use your … login on …?"), Don't allow · Allow, by click only:
Allow adds that website to the login and fills it. Never a password; the username is read from
the Vault for the row and nowhere else."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.request_keys import Keyed

# asking: a Vault login on a website it isn't saved for waits on Don't allow · Allow. filling:
# under way. filled: every field was filled. failed: the fill didn't go through (`reason`).
# declined: Don't allow. ended: the work it was asked for ended before the user answered.
type SavedLoginState = Literal["asking", "filling", "filled", "failed", "declined", "ended"]
# Where the login came from: the user's Vault, or a password manager in the cloud computer's
# browser, which keeps the login to itself.
type SavedLoginSource = Literal["vault", "1password", "bitwarden"]


class SavedLoginRow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    session_id: str
    # The browser_fill or password_manager step that filled or asked, so the row sits under that
    # reply.
    tool_call_id: str
    source: SavedLoginSource
    # The page's origin, as its address bar has it.
    site: str
    # What the user calls the login: its nickname, else its first site's host; a manager's name.
    title: str
    # The login's username, for the user's eyes only; "" when Atlas doesn't know it (a password
    # manager's, or a login since removed from the Vault).
    username: str = ""
    # The websites the login is saved for, as origins, on a row that asks; else empty.
    saved_for: list[str] = Field(default_factory=list[str])
    state: SavedLoginState
    # Why a fill failed, in the cloud computer's words.
    reason: str = ""
    asked_at: float
    settled_at: float | None = None


class SavedLoginRowPayload(BaseModel):
    """A saved login started filling, settled, or asked about a new website (right after its
    browser_fill step's tool.complete; the run ends next), or that ask settled."""

    model_config = ConfigDict(extra="forbid")
    row: SavedLoginRow


class SavedLoginListParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: str


class SavedLoginListResult(BaseModel):
    """Oldest first."""

    model_config = ConfigDict(extra="forbid")
    rows: list[SavedLoginRow]


class SavedLoginParams(Keyed):
    model_config = ConfigDict(extra="forbid")
    row_id: str


class SavedLoginResult(BaseModel):
    """The row as the user's answer left it."""

    model_config = ConfigDict(extra="forbid")
    row: SavedLoginRow
