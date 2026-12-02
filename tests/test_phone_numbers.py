"""Phone numbers in international form (E.164) through Google's libphonenumber (`phonenumbers`):
a number written without its country is read in the user's region, which their time zone gives,
so the same person matches however their number is written."""

import pytest

from atlas import config, phone_numbers


@pytest.mark.parametrize(
    "written", ["+1 415 555 0100", "(415) 555-0100", "4155550100", "415.555.0100", "1-415-555-0100"]
)
def test_a_us_number_written_any_way_is_one_international_number(written: str) -> None:
    assert phone_numbers.international(written, "US") == "+14155550100"


def test_a_number_with_its_country_needs_no_region() -> None:
    assert phone_numbers.international("+44 7700 900123", None) == "+447700900123"
    assert phone_numbers.international("0044 7700 900123", "GB") == "+447700900123"
    assert phone_numbers.international("07911 123456", "GB") == "+447911123456"


def test_a_number_read_in_the_users_region_must_be_a_real_number_there() -> None:
    """A US user in London writes "(415) 555-0100": read in GB it is the right length but no
    real number, so it is refused rather than made a +44 number that doesn't exist."""
    assert phone_numbers.international("(415) 555-0100", "GB") is None
    assert phone_numbers.international("98765 43210", "US") is None
    assert phone_numbers.international("98765 43210", "IN") == "+919876543210"


def test_a_number_without_its_country_or_a_region_is_none() -> None:
    assert phone_numbers.international("4155550100", None) is None
    assert phone_numbers.international("Priya", "US") is None
    assert phone_numbers.international("12", "US") is None


@pytest.mark.parametrize(
    ("zone", "region"),
    [("America/New_York", "US"), ("Asia/Kolkata", "IN"), ("Europe/London", "GB"), ("UTC", None)],
)
def test_the_users_region_is_their_time_zones_country(zone: str, region: str | None) -> None:
    config.save_rep_timezone(zone)

    assert phone_numbers.user_region() == region


def test_a_texting_handle_is_one_form_for_one_person() -> None:
    config.save_rep_timezone("America/Los_Angeles")

    assert phone_numbers.handle("(415) 555-0100") == "+14155550100"
    assert phone_numbers.handle(" Sam@Acme.com ") == "sam@acme.com"
    assert phone_numbers.handle("Priya") == "Priya"
