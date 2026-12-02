"""Secrets for the cloud computer's commands on the wire: Settings' methods (secret.list,
secret.save, secret.delete) and the Secret request card's (secret_request.list, .submit, .dismiss)
with its `secret_request.card` event. A secret's value crosses the wire only into the engine, on
the user's own save or Submit; no answer or event ever holds it
(docs/adr/2026-11-02-the-cloud-computers-commands-get-the-users-secrets.md)."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr

from atlas.api.contracts.request_keys import Keyed


class SecretListParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SavedSecret(BaseModel):
    """A saved secret as Settings lists it: its name and when it was saved, never its value."""

    model_config = ConfigDict(extra="forbid")

    name: str
    created_at: float
    updated_at: float


class SecretListResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    secrets: list[SavedSecret]


class SecretSaveParams(Keyed):
    """A secret the user typed in Settings: saved under `name`, replacing one of that name."""

    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, Field(min_length=1, max_length=128)]
    value: Annotated[SecretStr, Field(min_length=1, max_length=32 * 1024)]


class SecretDeleteParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, Field(min_length=1, max_length=128)]


class SecretDeleteResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    deleted: str


type SecretRequestState = Literal["waiting", "saved", "declined", "ended"]


class SecretRequest(BaseModel):
    """A Secret request card: what Atlas asked for (`name`, the variable commands read; `label`
    and `description`, as the card shows them) and how it stands. Never a value."""

    model_config = ConfigDict(extra="forbid")

    id: str
    session_id: str
    tool_call_id: str
    name: str
    label: str
    description: str
    state: SecretRequestState
    asked_at: float
    settled_at: float | None = None


class SecretRequestPayload(BaseModel):
    """Atlas asked for a secret (right after its request_secret step's tool.complete), or the
    request settled: saved, declined, or its work ended."""

    model_config = ConfigDict(extra="forbid")

    request: SecretRequest


class SecretRequestListParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str


class SecretRequestListResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    requests: list[SecretRequest]


class SecretRequestParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    request_id: str


class SecretRequestSubmitParams(Keyed):
    """The value the user pasted into a waiting Secret request card: saved, never answered back."""

    model_config = ConfigDict(extra="forbid")

    request_id: str
    value: Annotated[SecretStr, Field(min_length=1, max_length=32 * 1024)]


class SecretRequestResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request: SecretRequest
