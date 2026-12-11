"""The shared doors: one public address for every user's Gmail, Linear, GitHub and Slack notices,
each sent on to the profiles whose account the route broker verified."""

import hashlib
import json
import time

import pytest

from tests.gateway.servers import Server


def _shared(server: Server, **sections: object) -> dict[str, object]:
    document = json.loads(server.registry.read_text())
    document.update(sections)
    server.registry.write_text(json.dumps(document))
    return document


def _gmail_push(mailbox: str) -> bytes:
    import base64

    notice = base64.b64encode(json.dumps({"emailAddress": mailbox, "historyId": "7"}).encode())
    return json.dumps(
        {"message": {"data": notice.decode(), "messageId": "m-1"}, "subscription": "s"}
    ).encode()


def test_the_shared_gmail_door_sends_a_notice_to_the_profile_whose_mailbox_it_names(
    server: Server,
) -> None:
    door, alices = "f" * 32, "1" * 32
    _shared(
        server,
        shared_events={
            "gmail": {
                "route": door,
                "accounts": {"anna@acme.com": {"profile": "alice", "route": alices}},
            }
        },
    )
    gateway = server.gateway()
    push = _gmail_push("Anna@Acme.com")

    reached = gateway.post(
        "/events/google/" + door, content=push, headers={"authorization": "Bearer pubsub-jwt"}
    )
    nobody = gateway.post("/events/google/" + door, content=_gmail_push("eve@acme.com"))
    garbled = gateway.post("/events/google/" + door, content=b"not a push")

    assert reached.json() == {
        "profile": "alice",
        "provider": "google",
        "body": push.decode(),
        "query": "",
        "authorization": "Bearer pubsub-jwt",
        "channel": None,
        "route": alices,
    }
    # Pub/Sub retries anything but a success; a mailbox nobody routes is let go.
    assert (nobody.status_code, nobody.json()) == (202, {"accepted": False})
    assert garbled.status_code == 400


def test_the_shared_linear_door_sends_an_organizations_event_to_each_of_its_profiles(
    server: Server,
) -> None:
    door = "f" * 32
    _shared(
        server,
        shared_events={
            "linear": {
                "route": door,
                "accounts": {
                    "org-1": [
                        {"profile": "alice", "route": "1" * 32, "connection_id": "lin-a"},
                        {"profile": "bob", "route": "2" * 32, "connection_id": "lin-b"},
                    ]
                },
            }
        },
    )
    gateway = server.gateway()
    event = json.dumps({"organizationId": "org-1", "type": "Issue"}).encode()

    reached = gateway.post("/events/linear/" + door, content=event)
    elsewhere = gateway.post(
        "/events/linear/" + door, content=json.dumps({"organizationId": "org-9"}).encode()
    )

    assert reached.status_code == 200
    assert [
        (delivery["profile"], delivery["route"], delivery["connection"])
        for name in ("alice", "bob")
        for delivery in server.profiles[name].deliveries
    ] == [("alice", "1" * 32, "lin-a"), ("bob", "2" * 32, "lin-b")]
    assert (elsewhere.status_code, elsewhere.json()) == (200, {"accepted": False})


def test_the_shared_github_door_sends_an_installations_event_to_each_of_its_profiles(
    server: Server,
) -> None:
    door = "f" * 32
    _shared(
        server,
        shared_events={
            "github": {
                "route": door,
                "accounts": {
                    "7": [
                        {"profile": "alice", "route": "1" * 32, "connection_id": "gh-a"},
                        {"profile": "bob", "route": "2" * 32, "connection_id": "gh-b"},
                    ]
                },
            }
        },
    )
    gateway = server.gateway()
    event = json.dumps({"action": "completed", "installation": {"id": 7}}).encode()
    signed = {"X-Hub-Signature-256": "sha256=" + "a" * 64, "X-Atlas-GitHub-Connection": "gh-x"}

    reached = gateway.post("/events/github/" + door, content=event, headers=signed)
    elsewhere = gateway.post(
        "/events/github/" + door, content=json.dumps({"installation": {"id": 9}}).encode()
    )
    unopened = gateway.post("/events/github/" + "e" * 32, content=event)

    assert reached.status_code == 200
    # Each at its own route, naming the connection the route broker verified, its proof intact.
    assert [
        (d["profile"], d["route"], d["connection"], d["signature"], d["body"])
        for name in ("alice", "bob")
        for d in server.profiles[name].deliveries
    ] == [
        ("alice", "1" * 32, "gh-a", "sha256=" + "a" * 64, event.decode()),
        ("bob", "2" * 32, "gh-b", "sha256=" + "a" * 64, event.decode()),
    ]
    assert (elsewhere.status_code, elsewhere.json()) == (200, {"accepted": False})
    assert unopened.status_code == 404


def test_a_slack_members_own_membership_change_reaches_only_them(
    server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    import hmac

    secret = "gateway-slack-test-signing-012345"
    monkeypatch.setenv("ATLAS_SLACK_SIGNING_SECRET", secret)
    route = "c" * 32
    _shared(
        server,
        slack_events={
            route: [
                {"profile": "alice", "connection_id": "slack-alice", "workspace_id": "T1",
                 "user_id": "U1", "channel_ids": [f"C{n}" for n in range(500)]},
                {"profile": "bob", "connection_id": "slack-bob", "workspace_id": "T1",
                 "user_id": "U2", "channel_ids": ["C1"]},
            ]
        },
    )  # fmt: skip
    body = json.dumps(
        {
            "type": "event_callback",
            "team_id": "T1",
            "event": {"type": "member_joined_channel", "channel": "CNEW", "user": "U1"},
        }
    ).encode()
    stamp = str(int(time.time()))
    signed = hmac.new(secret.encode(), b"v0:" + stamp.encode() + b":" + body, hashlib.sha256)

    result = server.gateway().post(
        "/events/slack/" + route,
        content=body,
        headers={
            "x-slack-request-timestamp": stamp,
            "x-slack-signature": "v0=" + signed.hexdigest(),
        },
    )

    assert result.status_code == 202
    assert [d["connection"] for d in server.profiles["alice"].deliveries] == ["slack-alice"]
    assert server.profiles["bob"].deliveries == []


def test_many_profiles_do_not_make_the_shared_slack_door_disappear(
    server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.gateway.test_gateway import signed_slack

    secret = "gateway-slack-test-signing-012345"
    monkeypatch.setenv("ATLAS_SLACK_SIGNING_SECRET", secret)
    route = "c" * 32
    document = json.loads(server.registry.read_text())
    targets = [
        {
            "profile": "alice",
            "connection_id": "slack-alice",
            "workspace_id": "T1",
            "user_id": "U1",
            "channel_ids": ["C0DEAL"],
        }
    ]
    for suffix in "abcdefghijklmnopq":
        profile = "user-" + suffix
        document["profiles"][profile] = {}
        targets.extend(
            {
                "profile": profile,
                "connection_id": f"slack-{index}",
                "workspace_id": "OTHER",
                "user_id": f"U{index}",
                "channel_ids": ["COTHER"],
            }
            for index in range(64)
        )
    document["slack_events"] = {route: targets}
    server.registry.write_text(json.dumps(document))
    body, headers = signed_slack(secret)

    result = server.gateway().post("/events/slack/" + route, content=body, headers=headers)

    assert result.status_code == 202
    assert [d["connection"] for d in server.profiles["alice"].deliveries] == ["slack-alice"]
    assert server.profiles["bob"].deliveries == []
