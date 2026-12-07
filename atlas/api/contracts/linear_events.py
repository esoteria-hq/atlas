"""Validated Linear webhook input and receipt responses at the profile HTTP boundary."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class LinearIssueEventData(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: UUID
    teamId: UUID
    projectId: UUID | None = None
    assigneeId: str | None = Field(
        default=None,
        description=(
            "Who is part of the issue: the Linear app's webhook keeps only the user's own issues."
        ),
    )
    creatorId: str | None = None
    subscriberIds: list[str] = Field(default_factory=list[str])


type LinearIssueAction = Literal["create", "update", "remove"]


class LinearIssueEvent(BaseModel):
    model_config = ConfigDict(extra="ignore")
    organizationId: str = Field(min_length=1, max_length=128)
    webhookTimestamp: int
    type: Literal["Issue"]
    action: LinearIssueAction
    data: LinearIssueEventData


class LinearRevokedEvent(BaseModel):
    model_config = ConfigDict(extra="ignore")
    organizationId: str = Field(min_length=1, max_length=128)
    webhookTimestamp: int
    type: Literal["OAuthApp"]
    action: Literal["revoked"]
    oauthClientId: str = Field(min_length=1, max_length=128)


class LinearEventReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid")
    accepted: bool
    duplicate: bool
