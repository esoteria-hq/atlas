"""Synthetic transcript and CRM evidence connected through public OAuth."""

from datetime import timedelta
from typing import Any

from tests.api.test_ws_hubspot_connections import connect_hubspot
from tests.fakes.fake_hubspot import FakeHubSpot, HubSpotUser
from tests.fakes.hubspot_crm import contact


def connect_crm(rpc: Any, browser: Any, hubspot: FakeHubSpot) -> None:
    connect_hubspot(rpc, browser, hubspot, HubSpotUser("301", 9001, "rep@contoso.com"))


def seed(case: dict[str, Any], microsoft: Any, hubspot: FakeHubSpot, clock: Any) -> None:
    for transcript in case.get("transcripts", []):
        microsoft.answer_text(transcript["path"], transcript["text"])
        resource = transcript["path"].removesuffix("/content")
        metadata = {
            "id": resource.rsplit("/", 1)[-1],
            "createdDateTime": (clock() - timedelta(hours=1)).isoformat(),
            "transcriptContentUrl": "https://graph.microsoft.com/v1.0" + transcript["path"],
        }
        microsoft.answer("GET", resource, metadata)
        microsoft.answer("GET", resource.rsplit("/", 1)[0], {"value": [metadata]})
    for person in case.get("crm_contacts", []):
        hubspot.crm.add(
            contact(
                person["id"],
                person["email"],
                first=person["name"],
                title=person["title"],
                owner="301",
                modified=clock() - timedelta(days=10),
            )
        )
