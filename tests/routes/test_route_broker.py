"""The route broker: a profile routes only its own notices, and an account's shared-door entry
only after the vendor says the profile's sign-in is that account."""

import json
from pathlib import Path
from typing import Any

import pytest

from atlas.machines.broker import Caller
from atlas.routes.broker import RouteBroker
from atlas.routes.identities import (
    GitHubIdentity,
    IdentityError,
    LinearIdentity,
    SlackIdentity,
)
from atlas.routes.settings import GmailDoor, RouteSettings

pytestmark = pytest.mark.anyio

ROUTE = "a" * 32
OTHER_ROUTE = "b" * 32
GMAIL_DOOR = "c" * 32
SLACK_DOOR = "d" * 32
LINEAR_DOOR = "e" * 32
GITHUB_DOOR = "9" * 32
SETTINGS = RouteSettings(
    public_url="https://atlas.example.com",
    gmail=GmailDoor(GMAIL_DOOR, "projects/p/topics/gmail", "push@p.iam.gserviceaccount.com"),
    doors={"slack": SLACK_DOOR, "linear": LINEAR_DOOR, "github": GITHUB_DOOR},
)


class Vendors:
    """Who each sign-in belongs to, as the vendors would say."""

    async def gmail(self, token: str) -> str:
        if token == "anna-google":
            return "anna@acme.com"
        raise IdentityError("Google didn't recognise this sign-in.")

    async def slack(self, token: str) -> SlackIdentity:
        if token == "anna-slack":
            return SlackIdentity("T1", "U1", ("C1", "D1"))
        raise IdentityError("Slack didn't recognise this sign-in.")

    async def linear(self, token: str) -> LinearIdentity:
        names = {"anna-linear": "u-anna", "bob-linear": "u-bob"}
        if token in names:
            return LinearIdentity("org-1", names[token])
        raise IdentityError("Linear didn't recognise this sign-in.")

    async def github(self, token: str) -> GitHubIdentity:
        # Anna's own account's installation (7) and her company's (8), which Bob's reaches too.
        members = {
            "anna-github": GitHubIdentity("1", ("7", "8")),
            "bob-github": GitHubIdentity("2", ("8",)),
        }
        if token in members:
            return members[token]
        raise IdentityError("GitHub didn't recognise this sign-in.")


def broker(tmp_path: Path, settings: RouteSettings = SETTINGS) -> RouteBroker:
    registry = tmp_path / "gateway-registry.json"
    if not registry.exists():
        registry.write_text(
            json.dumps({"profiles": {"anna": {"token_sha256": "0" * 64}, "bob": {}}})
        )
    return RouteBroker(
        lambda: settings, Vendors(), registry, tmp_path / "registry.lock", group=None
    )


def registry(tmp_path: Path) -> dict[str, Any]:
    return json.loads((tmp_path / "gateway-registry.json").read_text())


ANNA, BOB = Caller(profile="anna"), Caller(profile="bob")


async def test_a_profile_learns_its_own_model_relay_address_and_nothing_is_written(
    tmp_path: Path,
) -> None:
    answer = await broker(tmp_path).answer(ANNA, {"op": "model_relay"})
    unset = await broker(tmp_path, RouteSettings()).answer(BOB, {"op": "model_relay"})

    assert answer == {"base_url": "https://atlas.example.com/model-relay/anna/v1"}
    assert "error" in unset
    assert registry(tmp_path) == {"profiles": {"anna": {"token_sha256": "0" * 64}, "bob": {}}}


@pytest.mark.parametrize("provider", ["graph", "twilio", "whatsapp_business"])
async def test_a_profile_routes_its_own_callback_and_learns_where_it_is(
    tmp_path: Path,
    provider: str,
) -> None:
    answer = await broker(tmp_path).answer(
        ANNA, {"op": "route", "provider": provider, "route": ROUTE, "connection_id": "c-1"}
    )

    assert answer == {"callback_url": f"https://atlas.example.com/events/{provider}/{ROUTE}"}
    assert registry(tmp_path)["source_events"] == {
        provider: {ROUTE: {"profile": "anna", "connection_id": "c-1"}}
    }


@pytest.mark.parametrize("provider", ["google", "twilio", "whatsapp_business"])
async def test_a_route_another_profile_holds_is_refused(tmp_path: Path, provider: str) -> None:
    routes = broker(tmp_path)
    await routes.answer(
        ANNA, {"op": "route", "provider": provider, "route": ROUTE, "connection_id": "c-1"}
    )

    answer = await routes.answer(
        BOB, {"op": "route", "provider": provider, "route": ROUTE, "connection_id": "c-9"}
    )

    assert answer == {"error": "That route belongs to another profile."}
    assert registry(tmp_path)["source_events"] == {
        provider: {ROUTE: {"profile": "anna", "connection_id": "c-1"}}
    }


async def test_a_verified_mailbox_routes_through_the_shared_gmail_door(tmp_path: Path) -> None:
    answer = await broker(tmp_path).answer(
        ANNA,
        {"op": "gmail", "route": ROUTE, "connection_id": "c-1", "token": "anna-google"},
    )

    assert answer == {
        "mailbox": "anna@acme.com",
        "callback_url": f"https://atlas.example.com/events/google/{GMAIL_DOOR}",
        "topic": "projects/p/topics/gmail",
        "service_account": "push@p.iam.gserviceaccount.com",
    }
    assert registry(tmp_path)["shared_events"] == {
        "gmail": {
            "route": GMAIL_DOOR,
            "accounts": {
                "anna@acme.com": {"profile": "anna", "route": ROUTE, "connection_id": "c-1"}
            },
        }
    }


async def test_a_sign_in_the_vendor_doesnt_recognise_routes_nothing(tmp_path: Path) -> None:
    answer = await broker(tmp_path).answer(
        ANNA, {"op": "gmail", "route": ROUTE, "connection_id": "c-1", "token": "forged"}
    )

    assert answer == {"error": "Google didn't recognise this sign-in."}
    assert "shared_events" not in registry(tmp_path)


async def test_a_mailbox_another_profile_verified_stays_theirs(tmp_path: Path) -> None:
    routes = broker(tmp_path)
    await routes.answer(
        ANNA, {"op": "gmail", "route": ROUTE, "connection_id": "c-1", "token": "anna-google"}
    )

    answer = await routes.answer(
        BOB,
        {"op": "gmail", "route": OTHER_ROUTE, "connection_id": "c-9", "token": "anna-google"},
    )

    assert answer == {
        "error": "anna@acme.com already reaches another profile.",
        "held_elsewhere": True,
    }


async def test_a_slack_member_is_routed_their_workspace_user_and_channels(tmp_path: Path) -> None:
    answer = await broker(tmp_path).answer(
        ANNA, {"op": "slack", "connection_id": "c-2", "token": "anna-slack"}
    )

    assert answer == {
        "route": SLACK_DOOR,
        "workspace_id": "T1",
        "user_id": "U1",
        "channel_ids": ["C1", "D1"],
    }
    assert registry(tmp_path)["slack_events"] == {
        SLACK_DOOR: [
            {
                "profile": "anna",
                "connection_id": "c-2",
                "workspace_id": "T1",
                "user_id": "U1",
                "channel_ids": ["C1", "D1"],
            }
        ]
    }


async def test_every_profile_in_a_linear_organization_is_routed(tmp_path: Path) -> None:
    routes = broker(tmp_path)
    await routes.answer(
        ANNA,
        {"op": "linear", "route": ROUTE, "connection_id": "c-3", "token": "anna-linear"},
    )

    answer = await routes.answer(
        BOB,
        {"op": "linear", "route": OTHER_ROUTE, "connection_id": "c-8", "token": "bob-linear"},
    )

    assert answer == {"organization_id": "org-1", "user_id": "u-bob"}
    assert registry(tmp_path)["shared_events"] == {
        "linear": {
            "route": LINEAR_DOOR,
            "accounts": {
                "org-1": [
                    {
                        "profile": "anna",
                        "route": ROUTE,
                        "connection_id": "c-3",
                        "user_id": "u-anna",
                    },
                    {
                        "profile": "bob",
                        "route": OTHER_ROUTE,
                        "connection_id": "c-8",
                        "user_id": "u-bob",
                    },
                ]
            },
        }
    }


async def test_a_github_sign_in_is_routed_by_each_installation_it_reaches(tmp_path: Path) -> None:
    routes = broker(tmp_path)
    anna = {"op": "github", "route": ROUTE, "connection_id": "c-4", "token": "anna-github"}
    await routes.answer(ANNA, anna)
    await routes.answer(
        BOB, {"op": "github", "route": OTHER_ROUTE, "connection_id": "c-9", "token": "bob-github"}
    )

    again = await routes.answer(ANNA, anna)
    taken = await routes.answer(
        BOB, {"op": "github", "route": OTHER_ROUTE, "connection_id": "c-9", "token": "anna-github"}
    )

    assert again == {"installation_ids": ["7", "8"], "user_id": "1"}
    anna_entry = {"profile": "anna", "route": ROUTE, "connection_id": "c-4", "user_id": "1"}
    bob_entry = {"profile": "bob", "route": OTHER_ROUTE, "connection_id": "c-9", "user_id": "2"}
    # Asked again (each start), Anna's entries are replaced, not doubled.
    assert registry(tmp_path)["shared_events"]["github"] == {
        "route": GITHUB_DOOR,
        "accounts": {"7": [anna_entry], "8": [bob_entry, anna_entry]},
    }
    assert taken == {
        "error": "That GitHub account already reaches another profile.",
        "held_elsewhere": True,
    }

    await routes.answer(ANNA, {"op": "forget", "connection_id": "c-4"})

    assert registry(tmp_path)["shared_events"]["github"]["accounts"] == {"8": [bob_entry]}


async def test_a_slack_member_another_profile_verified_stays_theirs(tmp_path: Path) -> None:
    routes = broker(tmp_path)
    await routes.answer(ANNA, {"op": "slack", "connection_id": "c-2", "token": "anna-slack"})

    answer = await routes.answer(
        BOB, {"op": "slack", "connection_id": "c-7", "token": "anna-slack"}
    )

    assert answer == {
        "error": "That Slack member already reaches another profile.",
        "held_elsewhere": True,
    }
    assert [t["profile"] for t in registry(tmp_path)["slack_events"][SLACK_DOOR]] == ["anna"]


async def test_a_linear_member_another_profile_verified_stays_theirs(tmp_path: Path) -> None:
    routes = broker(tmp_path)
    await routes.answer(
        ANNA,
        {"op": "linear", "route": ROUTE, "connection_id": "c-3", "token": "anna-linear"},
    )

    answer = await routes.answer(
        BOB,
        {"op": "linear", "route": OTHER_ROUTE, "connection_id": "c-8", "token": "anna-linear"},
    )

    assert answer == {
        "error": "That Linear member already reaches another profile.",
        "held_elsewhere": True,
    }


@pytest.mark.parametrize("provider", ["graph", "twilio", "whatsapp_business"])
async def test_forgetting_a_connection_removes_only_that_profiles_routes(
    tmp_path: Path,
    provider: str,
) -> None:
    routes = broker(tmp_path)
    for caller, request in [
        (ANNA, {"op": "route", "provider": provider, "route": ROUTE, "connection_id": "c-1"}),
        (ANNA, {"op": "gmail", "route": ROUTE, "connection_id": "c-1", "token": "anna-google"}),
        (ANNA, {"op": "slack", "connection_id": "c-2", "token": "anna-slack"}),
        (ANNA, {"op": "linear", "route": ROUTE, "connection_id": "c-1", "token": "anna-linear"}),
        (
            BOB,
            {"op": "linear", "route": OTHER_ROUTE, "connection_id": "c-1", "token": "bob-linear"},
        ),
    ]:
        await routes.answer(caller, request)

    answer = await routes.answer(ANNA, {"op": "forget", "connection_id": "c-1"})

    assert answer == {"forgotten": True}
    document = registry(tmp_path)
    assert document["source_events"] == {provider: {}}
    shared = document["shared_events"]
    assert shared["gmail"]["accounts"] == {}
    assert shared["linear"]["accounts"] == {
        "org-1": [
            {"profile": "bob", "route": OTHER_ROUTE, "connection_id": "c-1", "user_id": "u-bob"}
        ]
    }
    assert document["slack_events"][SLACK_DOOR][0]["connection_id"] == "c-2"


async def test_root_and_requests_naming_a_profile_are_refused(tmp_path: Path) -> None:
    routes = broker(tmp_path)
    request = {"op": "route", "provider": "graph", "route": ROUTE, "connection_id": "c-1"}

    assert await routes.answer(Caller(profile=None), request) == {
        "error": "Only a profile routes its own notices; root uses profilectl."
    }
    assert await routes.answer(ANNA, {**request, "profile": "bob"}) == {
        "error": "A profile routes only its own notices."
    }


async def test_a_door_the_server_hasnt_set_up_says_so(tmp_path: Path) -> None:
    routes = broker(tmp_path, RouteSettings("https://atlas.example.com"))

    answer = await routes.answer(
        ANNA, {"op": "gmail", "route": ROUTE, "connection_id": "c-1", "token": "anna-google"}
    )

    assert answer == {"error": "Instant Gmail isn't set up on this server yet."}
    assert await routes.answer(
        ANNA, {"op": "github", "route": ROUTE, "connection_id": "c-1", "token": "anna-github"}
    ) == {"error": "Instant GitHub isn't set up on this server yet."}
