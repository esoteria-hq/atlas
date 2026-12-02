"""A private fill on the cloud computer: the values go to the fill-private route in one request
body and nowhere else; their text shows nothing of them, and only a receipt comes back."""

import copy
import json
import logging
import pickle

import pytest

from atlas.integrations.cloud_computer import Asker, NoAnswer
from atlas.integrations.cloud_computer_private_fill import (
    FieldReceipt,
    PrivateFieldFill,
    PrivateFillReceipt,
    PrivateFills,
    PrivateValue,
)
from tests.fakes.fake_cloud_computer import FakeCloudComputer

pytestmark = pytest.mark.anyio

PASSWORD = "correct-horse-battery-9"
SIGNER = Asker(session_id="signer", trigger="chat", task_id="sign-in-to-acme", epoch=2)


def test_a_private_value_shows_nothing_of_itself() -> None:
    value = PrivateValue(PASSWORD)

    for text in (repr(value), str(value), f"{value}", f"{value!r}", f"{value:>40}".strip()):
        assert text == "PrivateValue(hidden)"
    fill = PrivateFieldFill("password", value, "password", label="Password")
    assert PASSWORD not in repr(fill)


def test_a_private_value_has_no_json_or_stored_form() -> None:
    value = PrivateValue(PASSWORD)

    with pytest.raises(TypeError):
        json.dumps(value)
    with pytest.raises(TypeError):
        pickle.dumps(value)
    with pytest.raises(TypeError):
        copy.deepcopy(value)
    assert not hasattr(value, "__dict__")


async def test_fill_private_sends_the_values_once_and_answers_the_receipt(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    fake = FakeCloudComputer()
    fake.page("https://acme.com/login", title="Sign in to Acme", snapshot="[4]<input id=email />")
    await fake.client().navigate("https://acme.com/login", SIGNER)

    receipt = await fake.client().private.fill(
        [
            PrivateFieldFill("username", PrivateValue("dana@acme.com"), "username", ref=4),
            PrivateFieldFill("password", PrivateValue(PASSWORD), "password", label="Password"),
        ],
        origin="https://acme.com",
        asker=SIGNER,
    )

    assert receipt == PrivateFillReceipt(
        fields=(FieldReceipt("username", "filled"), FieldReceipt("password", "filled")),
        submitted=False,
    )
    sent = [each for each in fake.requests if PASSWORD in json.dumps(each.body)]
    assert [each.path for each in sent] == ["/browser/fill-private"]
    assert sent[0].body == {
        "origin": "https://acme.com",
        "fields": [
            {"id": "username", "kind": "username", "target": {"ref": 4}, "value": "dana@acme.com"},
            {
                "id": "password",
                "kind": "password",
                "target": {"label": "Password"},
                "value": PASSWORD,
            },
        ],
        "submit_after_fill": False,
        "session_id": "signer",
        "trigger": "chat",
        "task_id": "sign-in-to-acme",
        "epoch": 2,
    }
    assert all(PASSWORD not in record.getMessage() for record in caplog.records)


async def test_a_field_the_page_wont_let_atlas_reach_comes_back_refused_with_its_words() -> None:
    fake = FakeCloudComputer()
    refused = FieldReceipt(
        "code",
        "refused",
        reason="other_site_frame",
        detail="The field is in a frame from another site, so nothing was typed in it.",
    )
    fake.private_fill = PrivateFillReceipt(fields=(refused,), submitted=False)

    receipt = await fake.client().private.fill(
        [PrivateFieldFill("code", PrivateValue("482913"), "otp", selector="#code")],
        origin="https://acme.com",
        asker=SIGNER,
        submit_after_fill=True,
    )

    assert receipt == PrivateFillReceipt(fields=(refused,), submitted=False)
    assert fake.requests[-1].body["submit_after_fill"] is True


@pytest.mark.parametrize(
    "answer",
    [
        {},
        {"fields": []},
        {"fields": ["not a field receipt"]},
        {"fields": [{"id": "code", "status": "unknown"}]},
        {"fields": [{"id": "another-field", "status": "filled"}]},
        {"fields": [{"id": "code", "status": "filled"}] * 2},
    ],
)
async def test_an_incomplete_fill_receipt_is_uncertain_after_dispatch(
    answer: dict[str, object],
) -> None:
    async def post(path: str, asker: Asker, body: dict[str, object]) -> dict[str, object]:
        return answer

    with pytest.raises(NoAnswer):
        await PrivateFills(post).fill(
            [PrivateFieldFill("code", PrivateValue("482913"), "otp", ref=4)],
            origin="https://acme.com",
            asker=SIGNER,
            submit_after_fill=True,
        )
