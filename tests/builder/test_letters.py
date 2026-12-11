"""The emails the builder sends through SES."""

import json
from pathlib import Path
from typing import Any

import pytest

from atlas.builder import letters

URL = "https://atlas.esoteria.ai"


class FakeSes:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    def send_email(self, **request: Any) -> dict[str, str]:
        self.sent.append(request)
        return {"MessageId": "m-1"}


def test_atlas_is_ready_tells_them_where_to_sign_in_from_esoterias_address() -> None:
    ses = FakeSes()
    sender = letters.Sender(address="Atlas <hello@esoteria.ai>", region="us-east-1")

    letters.send(ses, sender, "priya@acme.com", letters.ready("priya@acme.com", URL))

    [sent] = ses.sent
    assert sent["FromEmailAddress"] == "Atlas <hello@esoteria.ai>"
    assert sent["Destination"] == {"ToAddresses": ["priya@acme.com"]}
    simple = sent["Content"]["Simple"]
    assert simple["Subject"]["Data"] == "Atlas is ready for you"
    text = simple["Body"]["Text"]["Data"]
    assert f"{URL}\n" in text and f"{URL}/download" in text
    assert "priya@acme.com" in text


def test_a_free_plan_given_says_until_when() -> None:
    letter = letters.given("sam@acme.com", URL, until=1_798_761_600.0)

    assert "free until 1 January 2027" in letter.body


def test_a_build_that_failed_says_whether_they_were_refunded() -> None:
    assert "refunded in full" in letters.not_set_up(URL, refunded=True).body
    assert "refunded" not in letters.not_set_up(URL, refunded=False).body


def test_an_inviters_3_days_say_the_new_end_or_the_next_charges_new_day() -> None:
    free = letters.rewarded("dana@acme.com", 1_798_761_600.0, URL, paid=False)
    paid = letters.rewarded("dana@acme.com", 1_798_761_600.0, URL, paid=True)

    assert free.subject == paid.subject == "3 more days of Atlas for you"
    assert "dana@acme.com signed in to Atlas with your invite" in free.body
    assert "free until 1 January 2027" in free.body
    assert "next payment moves 3 days later, to 1 January 2027" in paid.body
    assert "Nothing is\ncharged" in paid.body


def test_the_warning_names_the_day_the_data_goes() -> None:
    letter = letters.deleting(1_798_761_600.0, URL)

    assert letter.subject == "Your Atlas data will be deleted on 1 January 2027"
    assert f"{URL}/plan" in letter.body


def test_the_sender_comes_from_the_servers_email_file(tmp_path: Path) -> None:
    settings = tmp_path / "email.json"
    settings.write_text(json.dumps({"from": "Atlas <hello@esoteria.ai>", "region": "eu-west-1"}))

    assert letters.sender_from(settings) == letters.Sender("Atlas <hello@esoteria.ai>", "eu-west-1")


def test_no_email_file_means_no_sender(tmp_path: Path) -> None:
    assert letters.sender_from(tmp_path / "email.json") is None


@pytest.mark.parametrize("document", [{"from": "hello@esoteria.ai"}, {"from": "", "region": "x"}])
def test_an_email_file_missing_a_field_is_refused(tmp_path: Path, document: object) -> None:
    settings = tmp_path / "email.json"
    settings.write_text(json.dumps(document))

    with pytest.raises(ValueError):
        letters.sender_from(settings)
