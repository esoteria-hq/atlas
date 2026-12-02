"""Find a time (free and busy times, the offer) and a meeting's link email: RPC descriptors."""

from atlas.api.contracts.calendar_offers import (
    CalendarOfferParams,
    CalendarOfferResult,
    CalendarSendLinkParams,
    CalendarSendLinkResult,
)
from atlas.api.contracts.meetings import CalendarFreeBusyParams, CalendarFreeBusyResult
from atlas.api.contracts.registry_types import MethodContract

CALENDAR_OFFER = MethodContract(
    "calendar.offer",
    CalendarOfferParams,
    CalendarOfferResult,
    "Draft the email offering two or three times as a card on Approvals, and follow its"
    " thread once it goes: when a guest's reply picks a time, a card to book it with a call"
    " link waits on Approvals. Followed for 14 days; nothing is sent or booked without the"
    " user's yes. Refused (invalid params) for a time already past, a guest left out of every"
    " draft, or an account that can't send mail or hold the calendar.",
)
CALENDAR_SEND_LINK = MethodContract(
    "calendar.send_link",
    CalendarSendLinkParams,
    CalendarSendLinkResult,
    "Draft the email with a meeting's join link to the people picked, as a card on"
    " Approvals. Refused (invalid params) for an unknown meeting, one with no link, or a"
    " person left out of every draft.",
)
CALENDAR_FREE_BUSY = MethodContract(
    "calendar.free_busy",
    CalendarFreeBusyParams,
    CalendarFreeBusyResult,
    "The user's and each guest's busy times on the chosen calendar account, for Find a time.",
)

OFFER_METHODS = (
    CALENDAR_OFFER,
    CALENDAR_SEND_LINK,
    CALENDAR_FREE_BUSY,
)
