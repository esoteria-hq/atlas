"""Connecting Instantly with a key: the Connectors list says where the key is and what Atlas will
ask once it is good; Atlas tests the key with one read and keeps it only when it works, refusing a
wrong key or a plan without API access in plain words; the workspace is the account; webhooks
pointing at a CRM recorder pre-fill the CRM-recording question, whose answer is the connection's
setting; and removing it forgets the key."""

from pathlib import Path
from typing import Any

import pytest

from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_instantly import FakeInstantly

type Json = dict[str, Any]

KEY = "inst-key-acme-0123456789"


@pytest.fixture
def acme(fake_instantly: FakeInstantly) -> FakeInstantly:
    """Priya's Instantly workspace, Acme Outbound, with a key she made for Atlas."""
    fake_instantly.add_workspace("ws-acme", "Acme Outbound", key=KEY)
    return fake_instantly


def add_key(rpc: Rpc, key: str = KEY, **settings: str) -> Json:
    return rpc.call(
        "connection.add_key", {"connector": "instantly", "key": key, "settings": settings}
    )


def instantly(rpc: Rpc) -> Json:
    connectors = rpc.call("connector.list")["connectors"]
    return next(c for c in connectors if c["id"] == "instantly")


def test_instantly_is_on_the_outreach_shelf_connected_by_a_key_with_where_to_find_it(
    rpc: Rpc,
) -> None:
    listed = instantly(rpc)

    assert listed == {
        "id": "instantly",
        "name": "Instantly",
        "what": "Your campaigns, their numbers and replies",
        "shelf": "outreach",
        "connects_by": "key",
        "key_help": {
            "words": (
                "In Instantly, open Settings, then Integrations, then API Keys. Press Create API"
                " Key, give it all scopes, and paste it here."
            ),
            "link": "https://app.instantly.ai/app/settings/integrations",
        },
        "settings": [
            {
                "id": "crm_recording",
                "label": "Does something already record your Instantly emails in your CRM?",
                "help": (
                    "Such as OutboundSync, a Zapier zap or a Make scenario. Atlas won't log the"
                    " same emails twice."
                ),
                "kind": "choice",
                "choices": [
                    {"value": "yes", "label": "Yes"},
                    {"value": "no", "label": "No"},
                    {"value": "not_sure", "label": "Not sure"},
                ],
                "asked": "after_key",
                "default": None,
                "secret": False,
            }
        ],
        "offered": True,
        "reads": "your campaigns, their numbers and the replies",
        "may_draft": "Campaigns, which launch only on your yes",
        "admin_invite": False,
        "connections": [],
        "why": None,
    }


def test_a_good_key_connects_the_workspace_after_one_read_of_its_campaigns(
    rpc: Rpc, acme: FakeInstantly
) -> None:
    added = add_key(rpc)

    assert added["refused"] is None
    assert added["guesses"] == {}
    connection = added["connection"]
    assert (connection["provider"], connection["address"], connection["name"]) == (
        "instantly",
        "",
        "Acme Outbound",
    )
    assert (connection["state"], connection["problem"], connection["settings"]) == (
        "connected",
        None,
        {},
    )
    first, *_ = acme.requests
    assert (first.method, first.path, first.params, first.key) == (
        "GET",
        "/api/v2/campaigns",
        {"limit": "1"},
        KEY,
    )
    assert {request.key for request in acme.requests} == {KEY}
    assert instantly(rpc)["connections"] == [connection]


def test_a_wrong_key_is_refused_in_plain_words_and_nothing_is_stored(
    rpc: Rpc, acme: FakeInstantly, isolated_home: Path
) -> None:
    added = add_key(rpc, "inst-key-typo")

    assert added == {
        "connection": None,
        "refused": "Instantly didn't accept that key. Check you copied all of it, then try again.",
        "guesses": {},
        "setup": None,
    }
    assert instantly(rpc)["connections"] == []
    assert not _files_holding(isolated_home, b"inst-key-typo")


def test_a_plan_without_api_access_is_refused_apart_from_a_wrong_key(
    rpc: Rpc, acme: FakeInstantly
) -> None:
    acme.without_api("ws-acme")

    added = add_key(rpc)

    assert added["refused"] == (
        "Instantly says your plan doesn't let apps connect. Move to a plan with API access, then"
        " try again."
    )
    assert instantly(rpc)["connections"] == []


def test_a_key_whose_scopes_dont_reach_the_campaigns_is_refused_saying_so(
    rpc: Rpc, acme: FakeInstantly
) -> None:
    acme.scoped(KEY, "/api/v2/campaigns")

    added = add_key(rpc)

    assert added["refused"] == (
        "That key isn't allowed to read your campaigns. In Instantly, make a key with all"
        " scopes, then paste it here."
    )
    assert instantly(rpc)["connections"] == []


@pytest.mark.parametrize(
    ("target", "recorder"),
    [
        ("https://api.outboundsync.com/v1/instantly/7f3a", "OutboundSync"),
        ("https://hooks.zapier.com/hooks/catch/123/abc/", "Zapier"),
        ("https://hook.eu1.make.com/k2j3h4", "Make"),
        ("https://hook.integromat.com/k2j3h4", "Make"),
    ],
)
def test_a_webhook_to_a_crm_recorder_pre_fills_yes_saying_which(
    rpc: Rpc, acme: FakeInstantly, target: str, recorder: str
) -> None:
    acme.add_webhook("ws-acme", "https://example.com/hooks/instantly")
    acme.add_webhook("ws-acme", target, event_type="email_sent")

    added = add_key(rpc)

    assert added["guesses"] == {
        "crm_recording": {
            "value": "yes",
            "because": (
                f"Your Instantly sends its emails to {recorder}, which records them in a CRM."
            ),
        }
    }
    assert added["connection"]["settings"] == {}


def test_no_guess_when_the_webhooks_go_elsewhere_or_the_plan_has_none(
    rpc: Rpc, acme: FakeInstantly
) -> None:
    acme.add_webhook("ws-acme", "https://hooks.example.com/outboundsync.com")
    assert add_key(rpc)["guesses"] == {}

    acme.without_webhooks("ws-acme")
    added = add_key(rpc)

    assert added["guesses"] == {}
    assert added["connection"]["state"] == "connected"


def test_the_reps_answer_is_the_connections_setting_and_can_be_changed(
    rpc: Rpc, acme: FakeInstantly
) -> None:
    connection = add_key(rpc)["connection"]

    answered = rpc.call(
        "connection.update",
        {"connection_id": connection["id"], "settings": {"crm_recording": "yes"}},
    )
    assert answered["connection"]["settings"] == {"crm_recording": "yes"}

    rpc.call(
        "connection.update",
        {"connection_id": connection["id"], "settings": {"crm_recording": "not_sure"}},
    )
    assert instantly(rpc)["connections"][0]["settings"] == {"crm_recording": "not_sure"}


def test_an_answer_given_with_the_key_is_kept_with_the_connection(
    rpc: Rpc, acme: FakeInstantly
) -> None:
    added = add_key(rpc, crm_recording="no")

    assert added["connection"]["settings"] == {"crm_recording": "no"}


@pytest.mark.parametrize(
    ("settings", "words"),
    [
        ({"crm_recording": "maybe"}, "takes one of: yes, no, not_sure"),
        ({"function_id": "t_123"}, "Atlas doesn't ask for function_id here."),
    ],
)
def test_a_setting_the_connector_doesnt_ask_or_cant_take_is_refused(
    rpc: Rpc, acme: FakeInstantly, settings: dict[str, str], words: str
) -> None:
    connection = add_key(rpc)["connection"]

    with pytest.raises(RpcError) as refused:
        rpc.call("connection.update", {"connection_id": connection["id"], "settings": settings})

    assert words in refused.value.message
    assert instantly(rpc)["connections"][0]["settings"] == {}


def test_updating_a_connection_that_isnt_there_is_refused(rpc: Rpc) -> None:
    with pytest.raises(RpcError) as refused:
        rpc.call("connection.update", {"connection_id": "nope", "settings": {}})

    assert refused.value.message == "No connection 'nope'."


def test_the_same_workspace_connected_again_is_one_connection_keeping_its_answer(
    rpc: Rpc, acme: FakeInstantly
) -> None:
    first = add_key(rpc)["connection"]
    rpc.call(
        "connection.update", {"connection_id": first["id"], "settings": {"crm_recording": "no"}}
    )
    acme.add_key("ws-acme", "inst-key-second")

    again = add_key(rpc, "inst-key-second")["connection"]

    assert again["id"] == first["id"]
    assert again["settings"] == {"crm_recording": "no"}
    assert len(instantly(rpc)["connections"]) == 1


def test_the_key_lives_only_in_a_file_only_the_profile_can_read(
    rpc: Rpc, acme: FakeInstantly, isolated_home: Path
) -> None:
    listed = str(add_key(rpc)) + str(rpc.call("connector.list"))

    holding = _files_holding(isolated_home, KEY.encode())
    assert [path.parent.name for path in holding] == ["credentials"]
    assert all(path.stat().st_mode & 0o777 == 0o600 for path in holding)
    assert KEY not in listed


def test_removing_it_forgets_the_key(rpc: Rpc, acme: FakeInstantly, isolated_home: Path) -> None:
    connection = add_key(rpc)["connection"]

    rpc.call("connection.remove", {"connection_id": connection["id"]})

    assert instantly(rpc)["connections"] == []
    assert not _files_holding(isolated_home, KEY.encode())


def test_instantly_is_never_started_as_a_sign_in(rpc: Rpc) -> None:
    with pytest.raises(RpcError):
        rpc.call("connection.start", {"provider": "instantly"})

    assert "instantly" not in rpc.call("connection.list")["providers"]


def _files_holding(home: Path, secret: bytes) -> list[Path]:
    return [path for path in home.rglob("*") if path.is_file() and secret in path.read_bytes()]
