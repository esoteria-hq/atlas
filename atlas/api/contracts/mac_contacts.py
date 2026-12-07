"""The Mac's own Contacts over the device line (`mac_contacts`; `desktop/src/main/mac-contacts/`),
read through the Helper's Contacts framework commands, as FindContacts reads them."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field


def _unset(value: object) -> bool:
    return value is None


class ContactsFindParams(BaseModel):
    """People in the Mac's Contacts whose name holds `query`'s words, or with that number or
    email."""

    model_config = ConfigDict(extra="forbid")

    query: Annotated[str, Field(min_length=1, max_length=200)]
    limit: Annotated[int, Field(ge=1, le=100)]


class MacContactPhone(BaseModel):
    model_config = ConfigDict(extra="forbid")

    number: str = Field(description="As the contact card writes it.")
    e164: str | None = Field(
        default=None,
        exclude_if=_unset,
        description=(
            "Sent by older desktops (the number by the Mac's region) and not read: the "
            "engine reads a number in the user's region "
            "(`atlas.tools.mac_contacts.listed`). Kept so they still fit."
        ),
    )
    label: str | None = Field(
        default=None, exclude_if=_unset, description="The card's label for it: mobile, work, home."
    )


class MacContact(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    organization: str | None = Field(default=None, exclude_if=_unset)
    phones: list[MacContactPhone]
    emails: list[str]


class ContactsFindResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contacts: list[MacContact]
    total: int = Field(description="How many matched, past the limit too.")
