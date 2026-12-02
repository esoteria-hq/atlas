"""Graph notification resources map onto the subscribed /me resource whatever casing Graph sends."""

import pytest

from atlas.integrations.graph_event_bindings import Binding, canonical_resource


def bound(resource: str = "me/messages", product: str = "mail", tenant: str = "") -> Binding:
    return Binding(
        "connection-one",
        resource,
        product,  # pyright: ignore[reportArgumentType] - the tests pass the Literal's values as plain strings
        "s" * 40,
        "sub-one",
        1,
        "https://atlas.test/events/graph/" + "d" * 32,
        1999999999,
        tenant,
        "rep-guid",
    )


@pytest.mark.parametrize(
    "resource",
    [
        "Users/rep-guid/Messages/AAMkAD=",
        "users/rep-guid/messages/AAMkAD=",
        "Users/rep-guid@tenant-one/Messages/AAMkAD=",
        "Users('rep-guid')/Messages('AAMkAD=')",
        "me/messages/AAMkAD=",
    ],
)
def test_graph_casing_and_tenant_forms_reach_the_subscribed_mailbox(resource: str) -> None:
    assert canonical_resource(bound(), resource, "tenant-one") == "me/messages/AAMkAD="


def test_a_stored_tenant_and_the_notification_tenant_both_bind_the_at_form() -> None:
    form = "users/rep-guid@tenant-one/messages/x"
    assert canonical_resource(bound(tenant="tenant-one"), form, "tenant-one") == "me/messages/x"
    assert canonical_resource(bound(), form, "tenant-two") is None
    assert canonical_resource(bound(tenant="tenant-two"), form, "tenant-one") is None
    assert canonical_resource(bound(), "users/rep-guid@/messages/x", "") is None


def test_ids_stay_exact_while_collections_ignore_case() -> None:
    assert canonical_resource(bound(), "Users/REP-GUID/Messages/x", "tenant-one") is None
    assert canonical_resource(bound(), "Users/other-guid/Messages/x", "tenant-one") is None
    assert canonical_resource(bound(), "Users/rep-guid/Events/x", "tenant-one") is None
    channel = bound("teams/team-A/channels/19:Chan@thread/messages", "teams")
    assert (
        canonical_resource(channel, "Teams('team-A')/Channels('19:Chan@thread')/Messages('m1')")
        == "teams/team-A/channels/19:Chan@thread/messages/m1"
    )
    assert canonical_resource(channel, "teams/team-a/channels/19:Chan@thread/messages/m1") is None
    assert (
        canonical_resource(channel, "teams/team-A/channels/19:Chan@thread/Messages/m1/Replies/r1")
        == "teams/team-A/channels/19:Chan@thread/messages/m1/replies/r1"
    )


def drive(*, own: bool) -> Binding:
    from dataclasses import replace

    return replace(bound("drives/b!abc/root", "drive"), own_drive=own)


@pytest.mark.parametrize("resource", ["/me/drive/root", "Users/rep-guid/drive/root"])
def test_only_the_users_own_onedrive_takes_notices_naming_their_drive(resource: str) -> None:
    assert canonical_resource(drive(own=True), resource) == "drives/b!abc/root"
    # A SharePoint drive an admin chose is not the user's OneDrive.
    assert canonical_resource(drive(own=False), resource) is None
    assert canonical_resource(drive(own=False), "drives/b!abc/root") == "drives/b!abc/root"


def test_graph_watches_the_users_onedrive_as_me_and_any_other_drive_by_its_id() -> None:
    import asyncio

    import httpx

    from atlas.integrations import graph_subscriptions

    asked: list[str] = []

    def graph(request: httpx.Request) -> httpx.Response:
        import json

        asked.append(json.loads(request.content)["resource"])
        return httpx.Response(201, json={"id": "sub", "expirationDateTime": "2100-01-01T00:00:00Z"})

    async def create_both() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(graph)) as http:
            for own in (True, False):
                await graph_subscriptions.create(http, "token", drive(own=own), 1999999999)

    asyncio.run(create_both())
    assert asked == ["me/drive/root", "drives/b!abc/root"]
