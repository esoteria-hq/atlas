"""Known excluded identities for supplier lookups: Left out pages' handles (LinkedIn profiles,
phones, WhatsApp numbers) and the prospect rows of people left out."""

import re
import sqlite3

from atlas.store import prospects
from atlas.store.left_out import left_out_pages, left_out_people


def excluded(
    database: sqlite3.Connection, *, email: str = "", linkedin: str = "", phone: str = ""
) -> bool:
    """Recognize excluded people even without a prospect row or an email handle."""
    if not any((email, linkedin, phone)):
        return False
    known = left_out_people(database)
    if prospects.is_left_out(prospects.Prospect(name="", email=email), known):
        return True
    handles = [handle for person in left_out_pages() for handle in person.handles]
    if linkedin and any(
        _linkedin(handle.removeprefix("linkedin:")) == _linkedin(linkedin)
        for handle in handles
        if handle.startswith("linkedin:")
    ):
        return True
    numbers = [handle.removeprefix("whatsapp:") for handle in handles]
    phones = [_phone(number) for number in numbers if number.startswith("+")]
    if phone and _phone(phone) in phones:
        return True
    rows = database.execute(
        "SELECT name,company,website,email,linkedin,phone FROM prospect_rows WHERE"
        " linkedin != '' OR email != '' OR phone != ''"
    ).fetchall()
    for name, company, website, address, profile, number in rows:
        matches = (
            email
            and address.casefold() == email.casefold()
            or linkedin
            and profile
            and _linkedin(profile) == _linkedin(linkedin)
            or phone
            and number
            and _phone(number) == _phone(phone)
        )
        if matches and prospects.is_left_out(
            prospects.Prospect(name=name, company=company, website=website, email=address), known
        ):
            return True
    return False


def _linkedin(value: str) -> str:
    """A LinkedIn profile as compared: a page's `linkedin:in/priya` is linkedin.com/in/priya."""
    profile = re.sub(r"^(https?://)?(www\.)?(linkedin\.com/)?", "", value.strip().lower())
    return profile.rstrip("/")


def _phone(value: str) -> str:
    digits = re.sub(r"\D", "", value)
    if value.strip().startswith("00"):
        digits = digits[2:]
    return digits[1:] if len(digits) == 11 and digits.startswith("1") else digits
