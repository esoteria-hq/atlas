"""Phone numbers in international form (E.164: "+", the country code, the number) through Google's
libphonenumber (the `phonenumbers` package), so a person is one handle however their number is
written: `+1 415 555 0100`, `(415) 555-0100` and `4155550100` are all `+14155550100`. A number
written without its country is read in the user's region, the country of their time zone."""

import phonenumbers

from atlas import config, time_zones


def international(number: str, region: str | None) -> str | None:
    """`number` in international form, read in `region` (a country code such as "US") when it has
    no country of its own; None when it can't be one: no country and no region, not a number a
    phone could have, or, read in `region`, not a real number there (a US number written in the
    US way by a user travelling in the UK isn't made a +44 number that doesn't exist)."""
    try:
        parsed = phonenumbers.parse(number, region, keep_raw_input=True)
    except phonenumbers.NumberParseException:
        return None
    guessed = parsed.country_code_source == phonenumbers.CountryCodeSource.FROM_DEFAULT_COUNTRY
    real = phonenumbers.is_valid_number if guessed else phonenumbers.is_possible_number
    if not real(parsed):
        return None
    return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)


def user_region() -> str | None:
    """The country of the user's time zone ("US" for America/New_York); None when it isn't known
    or the zone is no country's (UTC)."""
    zone = config.rep_timezone()
    return time_zones.country(zone.key) if zone is not None else None


def handle(given: str) -> str:
    """How Messages addresses one person: an email in small letters, a number in international
    form (in the user's region when it has no country), else `given` as it is, trimmed."""
    plain = given.strip()
    if "@" in plain:
        return plain.lower()
    return international(plain, user_region()) or plain
