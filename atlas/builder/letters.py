"""The emails Atlas sends on its own, from the builder, and how they go: through Amazon SES (v2)
from the address `/etc/atlas/email.json` names (`{"from": "Atlas <hello@esoteria.ai>", "region":
"us-east-1"}`); without that file nothing is sent and the builder says so in its log.

Stripe sends the receipts and failed-payment emails itself; these are the ones only Atlas knows to
send: its Atlas is ready, a Free plan given, an invited guest's download link, its reminder and
the end of their free week, the user's invite put on their phone, an inviter's 3 more days
for a guest who started, a build that couldn't be made (refunded), room on a full server, and
the warning before a Locked Account's data is deleted.
"""

import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol, cast


@dataclass(frozen=True)
class Sender:
    address: str
    region: str


@dataclass(frozen=True)
class Letter:
    subject: str
    body: str


class SesClient(Protocol):
    def send_email(self, **request: Any) -> Any: ...


def sender_from(path: Path) -> Sender | None:
    """The sender the file names; None without the file, ValueError for one missing a field."""
    try:
        document = json.loads(path.read_text())
    except FileNotFoundError:
        return None
    fields = cast(dict[str, Any], document) if isinstance(document, dict) else {}
    address, region = fields.get("from"), fields.get("region")
    if not (isinstance(address, str) and address and isinstance(region, str) and region):
        raise ValueError(f'{path} needs a sender address ("from") and an AWS "region"')
    return Sender(address, region)


def send(ses: SesClient, sender: Sender, to: str, letter: Letter) -> None:
    ses.send_email(
        FromEmailAddress=sender.address,
        Destination={"ToAddresses": [to]},
        Content={
            "Simple": {
                "Subject": {"Data": letter.subject, "Charset": "UTF-8"},
                "Body": {"Text": {"Data": letter.body, "Charset": "UTF-8"}},
            }
        },
    )


def ready(email: str, server_url: str) -> Letter:
    return Letter(
        "Atlas is ready for you",
        "Hi,\n\n"
        "Your Atlas is set up. Sign in with the Google or Microsoft account for\n"
        f"{email}:\n\n"
        f"    {server_url}\n\n"
        f"{_THE_APP.format(server_url=server_url)}"
        "Esoteria\n",
    )


def given(email: str, server_url: str, until: float | None) -> Letter:
    """A Free plan, given before they've signed in."""
    ends = f", free until {date(until)}" if until is not None else ", free"
    return Letter(
        "You've been given Atlas",
        "Hi,\n\n"
        f"Esoteria has given you Atlas{ends}. Sign in with the Google or Microsoft account\n"
        f"for {email} and your Atlas is set up straight away:\n\n"
        f"    {server_url}\n\n"
        f"{_THE_APP.format(server_url=server_url)}"
        "Esoteria\n",
    )


def invited(email: str, inviter: str | None, server_url: str) -> Letter:
    """To a guest who just joined through an invite link: where the Mac app is."""
    who = f"{inviter} invited you" if inviter else "You've been invited"
    return Letter(
        "Your Atlas invite: get the Mac app",
        "Hi,\n\n"
        f"{who} to Atlas, free for a week. Your week starts when you first\n"
        "open Atlas on your Mac, not before.\n\n"
        "1. On your Mac, download Atlas:\n\n"
        f"    {server_url}/download\n\n"
        "2. Open it, drag Atlas to Applications, and sign in with the Google or\n"
        f"   Microsoft account for {email}.\n\n"
        f"No Mac? Atlas also works in your browser at {server_url}\n\n"
        "Esoteria\n",
    )


def invite_on_phone(phone_page: str) -> Letter:
    """To a user who asked for their invite on their phone: its phone page, to save there."""
    return Letter(
        "Your Atlas invite, for your phone",
        "Hi,\n\n"
        "Open this on your phone to show your invite's QR code to anyone you want to give\n"
        "Atlas to:\n\n"
        f"    {phone_page}\n\n"
        "Then add it to your home screen (Share, then Add to Home Screen on an iPhone; the\n"
        "menu, then Add to Home screen on Android), and it's there whenever someone asks.\n"
        "Each person who scans it gets Atlas free for a week.\n\n"
        "Esoteria\n",
    )


def not_started_yet(email: str, server_url: str) -> Letter:
    """To a guest who joined and hasn't opened the app since."""
    return Letter(
        "Your free week of Atlas is waiting",
        "Hi,\n\n"
        "Your place is held and your free week hasn't started: it starts when you first\n"
        "open Atlas on your Mac. Download it here:\n\n"
        f"    {server_url}/download\n\n"
        f"Then sign in with the Google or Microsoft account for {email}.\n\n"
        "Esoteria\n",
    )


def week_ending(until: float, server_url: str) -> Letter:
    return Letter(
        f"Your free week of Atlas ends on {date(until)}",
        "Hi,\n\n"
        f"Your free week of Atlas ends on {date(until)}. To keep your Atlas working, with\n"
        "everything as it is, start your plan before then:\n\n"
        f"    {server_url}/plan\n\n"
        "After that day Atlas pauses, and your data is kept for 90 days.\n\n"
        "Esoteria\n",
    )


def rewarded(guest: str, until: float, server_url: str, *, paid: bool) -> Letter:
    """To an inviter whose guest started their free week: the 3 days it earned them."""
    earned = (
        f"your next payment moves 3 days later, to {date(until)}. Nothing is\ncharged for the move."
        if paid
        else f"your Atlas is now free until {date(until)}."
    )
    return Letter(
        "3 more days of Atlas for you",
        "Hi,\n\n"
        f"{guest} signed in to Atlas with your invite, so you get 3 more days:\n"
        f"{earned}\n\n"
        "Each guest who starts their free week adds 3 days more. Your invite link\n"
        f"is in Atlas, or at {server_url}.\n\n"
        "Esoteria\n",
    )


def not_set_up(server_url: str, *, refunded: bool) -> Letter:
    charged = (
        "Your payment has been refunded in full and your plan cancelled, so you haven't been\n"
        "charged. "
        if refunded
        else ""
    )
    return Letter(
        "We couldn't set up your Atlas",
        "Hi,\n\n"
        "Sorry: setting up your Atlas didn't work, and we've been told what went wrong.\n"
        f"{charged}You can try again any time at\n\n"
        f"    {server_url}/plan\n\n"
        "Esoteria\n",
    )


def room(server_url: str) -> Letter:
    return Letter(
        "There's room for your Atlas now",
        "Hi,\n\n"
        "Atlas was at capacity when you came. There's room now: start your plan at\n\n"
        f"    {server_url}/plan\n\n"
        "Esoteria\n",
    )


def deleting(on: float, server_url: str) -> Letter:
    return Letter(
        f"Your Atlas data will be deleted on {date(on)}",
        "Hi,\n\n"
        "Your Atlas plan has ended, so Atlas is paused and your data is kept for now.\n"
        f"On {date(on)} your Atlas, its data and its cloud computer will be deleted for good.\n"
        "Restart your plan before then to keep everything as it was:\n\n"
        f"    {server_url}/plan\n\n"
        "Esoteria\n",
    )


_THE_APP = (
    "Atlas works in your browser there. For Dictate, Compose and your Mac's iMessage\n"
    "and Notes, get the Atlas app from {server_url}/download and sign in to it\n"
    "the same way.\n\n"
)


def date(at: float) -> str:
    """`at` as the user reads a date: "17 October 2026" (UTC)."""
    return time.strftime("%-d %B %Y", time.gmtime(at))
