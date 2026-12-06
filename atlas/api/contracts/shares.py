"""Shares of the user's files and Canvases (.scratch/files-and-documents/issues/20 and 21)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.request_keys import Keyed

# The longest a link may stay open, as `atlas.store.file_shares.MOST_DAYS`, which also refuses a
# link that never ends and a person who isn't an email.
MOST_DAYS = 90


class ShareTarget(BaseModel):
    """A published file, or a Canvas by any of its files (its newest version is what opens)."""

    model_config = ConfigDict(extra="forbid")
    file_id: str = Field(min_length=1, max_length=100)


class ShareCreateParams(Keyed, ShareTarget):
    """With `people`, a share only they open, signing in at the website with those emails;
    without, a link anyone holding it opens, which must end within `MOST_DAYS` days."""

    people: list[str] = Field(default_factory=list[str], max_length=20)
    expires_in_days: int | None = Field(default=None, ge=1, le=MOST_DAYS)


type ShareKind = Literal["people", "link"]


class ShareView(BaseModel):
    """One share: with whom (`people`) or as a link, its address, and when it ends (None: when the
    user revokes it)."""

    model_config = ConfigDict(extra="forbid")
    id: str
    kind: ShareKind
    people: list[str]
    url: str
    created_at: float
    expires_at: float | None


class ShareCreateResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    share: ShareView


class ShareListResult(BaseModel):
    """The shares open now, the newest first, and whether anyone but the user can reach this Atlas.

    `reachable` is False on a self-hosted Atlas, which its app reaches at its own computer's
    address: no share is made or listed there, and Share offers Download instead."""

    model_config = ConfigDict(extra="forbid")
    shares: list[ShareView]
    reachable: bool


class ShareRevokeParams(Keyed):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=100)


class ShareRevokeResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revoked: bool
