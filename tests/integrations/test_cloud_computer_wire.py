"""The engine reads the cloud computer's wire as published (`cloud_computer/wire.json`)."""

from collections.abc import Callable
from typing import Any

import httpx
import pytest

from atlas import paths
from atlas.integrations.cloud_computer_answers import (
    ACTS_ON_PAGE,
    MAY_HAVE_ACTED,
    SCREEN_ON_REFUSAL,
    NameTaken,
    answered,
)
from atlas.integrations.cloud_computer_checkout import CheckoutResult, checkout_result
from atlas.integrations.cloud_computer_parked import parked_from, send_result
from atlas.integrations.cloud_computer_password_managers import (
    ManagerStatus,
    _status,  # pyright: ignore[reportPrivateUsage] - the test checks the status reading alone
)
from atlas.integrations.cloud_computer_private_fill import (
    FieldCheck,
    FieldReceipt,
    PrivateFillReceipt,
    preflight_answer,
    private_fill_receipt,
)
from atlas.integrations.cloud_computer_storage import (
    CloudStorageStatus,
    StorageEntry,
    storage_status_from_response,
)
from atlas.integrations.cloud_computer_types import (
    Challenge,
    ControlOutcome,
    DialogOutcome,
    DownloadOutcome,
    DownloadStatus,
    HiddenInstructions,
    InputOutcome,
    Page,
    Parked,
    ParkedField,
    SendResult,
    Tab,
    Tabs,
    WaitOutcome,
    page_from_response,
    tabs_from_response,
)
from atlas.integrations.cloud_computer_wire import wire

_QUOTE = DownloadOutcome("downloads/quote.pdf", "quote.pdf", 2048)
_PRICING = Tab(2, "https://acme.test/pricing", "Pricing", False)
PAGE = Page(
    url="https://acme.test/",
    title="Acme",
    snapshot="[1] <button>Book a demo</button>",
    notice="The tab crashed and opened again.",
    challenge=Challenge("captcha", "hCaptcha", "mac"),
    hidden_instructions=HiddenInstructions("acme.test", 2),
    download_status=(
        DownloadStatus("download-1", "quote.pdf", "completed", 2048, 2048, _QUOTE, "Saved."),
    ),
    wait=WaitOutcome(matched=True, timed_out=False, loading=False, detail="Found it."),
    input=InputOutcome("Ada", matches=True, autocomplete=True, truncated=False),
    control=ControlOutcome(checked=True, selected=["Annual"], matches=True, detail="Ticked."),
    download_updates=(_QUOTE,),
    new_tabs=(_PRICING,),
    tab_notice="Clicking opened a new tab.",
    dialog=DialogOutcome("dialog-1", "confirm", "Leave?", "pending"),
    time_zone="America/New_York",
    change="navigated",
)

READS: dict[str, tuple[Callable[[dict[str, Any]], object], object]] = {
    "Page": (page_from_response, PAGE),
    "Tabs": (
        tabs_from_response,
        Tabs([Tab(1, "https://acme.test/", "Acme", True), _PRICING], PAGE),
    ),
    "Parked": (
        parked_from,
        Parked(
            parked_id="parked-1",
            url="https://acme.test/contact",
            title="Contact",
            button="Send",
            fields=[ParkedField("Message", "Hello", one_line=False)],
            picture="/9j/4AAQ",
            total="Total due today $1,296.00",
        ),
    ),
    "SendOutcome": (
        send_result,
        SendResult("changed", "The message no longer said what the card showed."),
    ),
    "PrivateFillReceipt": (
        private_fill_receipt,
        PrivateFillReceipt(
            fields=(
                FieldReceipt(
                    "password",
                    "refused",
                    "not_a_password_field",
                    "That field isn't a password field.",
                ),
            ),
            submitted=True,
        ),
    ),
    "PrivatePreflight": (
        preflight_answer,
        (FieldCheck("code", "reachable", "one_line", "Fine.", one_line=True),),
    ),
    "CheckoutOutcome": (
        checkout_result,
        CheckoutResult("declined", "Your card was declined.", PAGE, "/9j/4AAQ"),
    ),
    "ManagerStatus": (
        _status,
        ManagerStatus(
            name="bitwarden", installed=True, connected=True, unlocked=False, stays_unlocked=True
        ),
    ),
    "StorageStatus": (
        storage_status_from_response,
        CloudStorageStatus(
            used_bytes=512_000,
            limit_bytes=10_737_418_240,
            warning=True,
            free_bytes=1_073_741_824,
            total_bytes=10_737_418_240,
            pressure="soft",
            episode_id="ep-disk-1",
            largest=(StorageEntry(path="downloads", bytes=4_294_967_296, kind="folder"),),
        ),
    ),
}


def test_the_engine_reads_the_wire_the_service_publishes_beside_it() -> None:
    assert paths.cloud_computer_wire_file().is_file()
    assert "/browser/click" in wire()["routes"]


@pytest.mark.parametrize("kind", sorted(READS))
def test_the_engines_parser_reads_every_field_of_the_services_example(kind: str) -> None:
    parse, expected = READS[kind]

    assert parse(wire()["examples"][kind]["example"]) == expected


def test_every_example_the_service_publishes_is_read_here() -> None:
    assert sorted(wire()["examples"]) == sorted(READS)


def test_the_route_sets_are_the_services_declarations() -> None:
    declared = set(wire()["routes"])

    assert declared >= ACTS_ON_PAGE | MAY_HAVE_ACTED | SCREEN_ON_REFUSAL
    assert {"/browser/navigate", "/browser/back"} <= ACTS_ON_PAGE - MAY_HAVE_ACTED
    assert {"/browser/click", "/terminal/run", "/computer/action"} <= MAY_HAVE_ACTED
    assert {"/browser/navigate", "/computer/open"} == SCREEN_ON_REFUSAL


def test_a_refusal_the_service_marks_taken_is_a_taken_name_whatever_its_words() -> None:
    taken = wire()["$defs"]["NameTakenRefusal"]["properties"]["name"]["const"]
    refused = httpx.Response(409, json={"error": "Pick another name.", "name": taken})

    with pytest.raises(NameTaken):
        answered(refused, refused.json())
