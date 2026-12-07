"""Find a time's "Offer these times" and a meeting's "Send the link": each drafts its email as a
card on Approvals through the engine, never a background chat."""

from datetime import timedelta
from typing import Self

from pydantic import AwareDatetime, Field, field_validator, model_validator

from atlas.api.contracts.approvals import ApprovalCard
from atlas.api.contracts.meetings import CalendarCreateParams, Wire
from atlas.api.contracts.request_keys import Keyed


class OfferedTime(Wire):
    start: AwareDatetime
    end: AwareDatetime

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.end <= self.start or self.end - self.start > timedelta(hours=8):
            raise ValueError("Each time ends after it starts, within the day.")
        return self


class CalendarOfferParams(Keyed, Wire):
    """Two or three times offered to at most ten guests (past ten, an email is a list send).

    `connection_id` is the account it goes from and books on (the selected calendar's when
    absent); `title` names the meeting it books (by the guests when empty); `note` is the user's
    own words for the email; `decides_for_group` is the guest who may choose the time for
    everyone (absent: every guest must agree)."""

    guests: list[str] = Field(min_length=1, max_length=10)
    blocks: list[OfferedTime] = Field(min_length=2, max_length=3)
    duration_minutes: int = Field(ge=5, le=480)
    title: str = Field(default="", max_length=300)
    note: str = Field(default="", max_length=2000)
    connection_id: str | None = None
    decides_for_group: str | None = Field(default=None, max_length=320)

    @field_validator("guests")
    @classmethod
    def addresses(cls, values: list[str]) -> list[str]:
        return CalendarCreateParams.addresses(values)

    @model_validator(mode="after")
    def decider_is_a_guest(self) -> Self:
        if self.decides_for_group is None:
            return self
        decider = self.decides_for_group.strip().lower()
        guest = next((guest for guest in self.guests if guest.lower() == decider), None)
        if guest is None:
            raise ValueError("Whoever picks the time for everyone is one of the guests.")
        self.decides_for_group = guest
        return self

    @field_validator("blocks")
    @classmethod
    def soonest_first(cls, values: list[OfferedTime]) -> list[OfferedTime]:
        ordered = sorted(values, key=lambda block: block.start)
        if len({block.start for block in ordered}) < len(ordered):
            raise ValueError("Offer each time once.")
        return ordered


class CalendarOfferResult(Wire):
    """The offering email's card, waiting on Approvals; the offer Atlas follows once it goes."""

    offer_id: str
    card: ApprovalCard


class CalendarSendLinkParams(Keyed, Wire):
    """The meeting's join link to at most ten people, with the user's own `note` when given."""

    meeting_id: str = Field(min_length=1, max_length=100)
    people: list[str] = Field(min_length=1, max_length=10)
    note: str = Field(default="", max_length=2000)

    @field_validator("people")
    @classmethod
    def addresses(cls, values: list[str]) -> list[str]:
        return CalendarCreateParams.addresses(values)


class CalendarSendLinkResult(Wire):
    card: ApprovalCard
