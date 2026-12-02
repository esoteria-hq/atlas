"""Changes to an owned provider sequence keep its personalized drafts and progress: a tone
correction updates the leads already there without resetting progress, corrections can return to
earlier wording, an exclusion removes only the owned queued lead while paused and removing it never
brings a recipient back, and confirmed recipient additions survive a later settings failure."""

from atlas.store.prospects import Prospect
from tests.api.campaign_sending_cases import requested
from tests.api.owned_campaign import buyers
from tests.api.rpc import Rpc
from tests.fakes.fake_instantly import FakeInstantly
from tests.fakes.fake_openai import FakeOpenAI


def test_provider_tone_correction_updates_existing_leads_without_resetting_progress(
    owned_campaign: tuple[str, str],
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_instantly: FakeInstantly,
) -> None:
    campaign_id, external_id = owned_campaign
    added = next(r for r in fake_instantly.requests if r.path.endswith("/leads/add"))
    original_email = added.body["leads"][0]["email"]
    fake_instantly.set_numbers(external_id, emails_sent_count=1)
    corrected = requested(
        fake_openai,
        rpc,
        "UpdateCampaign",
        {
            "action": "revise",
            "campaign_id": campaign_id,
            "expected_revision": 1,
            "changes": {"tone": "short and warm"},
        },
    )
    assert corrected["campaign"]["status"] == "paused"
    person_id = corrected["campaign"]["plan"]["prospect_list_id"] + ":1"
    requested(
        fake_openai,
        rpc,
        "UpdateCampaignPerson",
        {
            "action": "draft",
            "campaign_id": campaign_id,
            "expected_revision": 2,
            "person_id": person_id,
            "sequence_step_id": "intro",
            "subject": "A short question",
            "body": "Hi Priya, could Atlas help your team?",
        },
    )
    synced = requested(
        fake_openai,
        rpc,
        "EditInstantlyCampaignQueue",
        {
            "campaign_id": campaign_id,
            "expected_revision": 2,
        },
    )
    assert synced["status"] == "completed", synced
    patches = [r for r in fake_instantly.requests if "/leads/" in r.path and r.method == "PATCH"]
    assert len(patches) == 1
    assert (
        patches[0].body["custom_variables"]["atlasBody_0"]
        == "Hi Priya, could Atlas help your team?"
    )
    assert fake_instantly.leads_in(external_id) == [original_email]
    requested(
        fake_openai,
        rpc,
        "UpdateCampaign",
        {
            "campaign_id": campaign_id,
            "expected_revision": 2,
            "action": "resume",
        },
    )
    launched = requested(
        fake_openai,
        rpc,
        "LaunchCampaign",
        {
            "campaign_id": campaign_id,
            "expected_revision": 3,
        },
    )
    assert launched["status"] == "completed", launched
    checked = requested(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    assert checked["campaign"]["progress"]["sent"] == 1
    assert len([r for r in fake_instantly.requests if r.path.endswith("/leads/add")]) == 1


def test_provider_corrections_can_return_to_earlier_wording(
    owned_campaign: tuple[str, str],
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_instantly: FakeInstantly,
) -> None:
    campaign_id, external_id = owned_campaign
    for revision, tone, body in [
        (1, "warm", "Hello Priya"),
        (2, "brief", "A question"),
        (3, "warm", "Hello Priya"),
    ]:
        corrected = requested(
            fake_openai,
            rpc,
            "UpdateCampaign",
            {
                "action": "revise",
                "campaign_id": campaign_id,
                "expected_revision": revision,
                "changes": {"tone": tone},
            },
        )
        requested(
            fake_openai,
            rpc,
            "UpdateCampaignPerson",
            {
                "action": "draft",
                "campaign_id": campaign_id,
                "expected_revision": revision + 1,
                "person_id": corrected["campaign"]["plan"]["prospect_list_id"] + ":1",
                "sequence_step_id": "intro",
                "subject": "Question",
                "body": body,
            },
        )
        synced = requested(
            fake_openai,
            rpc,
            "EditInstantlyCampaignQueue",
            {
                "campaign_id": campaign_id,
                "expected_revision": revision + 1,
            },
        )
        assert synced["status"] == "completed", synced
    patches = [r for r in fake_instantly.requests if "/leads/" in r.path and r.method == "PATCH"]
    assert len(patches) == 3
    assert patches[-1].body["custom_variables"]["atlasBody_0"] == "Hello Priya"
    assert fake_instantly.leads_in(external_id) == ["priya@acme.com"]


def test_provider_exclusion_removes_only_the_owned_queued_lead_while_paused(
    owned_campaign: tuple[str, str],
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_instantly: FakeInstantly,
) -> None:
    campaign_id, external_id = owned_campaign
    corrected = requested(
        fake_openai,
        rpc,
        "UpdateCampaign",
        {
            "action": "revise",
            "campaign_id": campaign_id,
            "expected_revision": 1,
            "changes": {"exclusions": ["priya@acme.com"]},
        },
    )
    assert corrected["provider_control"]["status"] == "completed", corrected
    synced = requested(
        fake_openai,
        rpc,
        "EditInstantlyCampaignQueue",
        {
            "campaign_id": campaign_id,
            "expected_revision": 2,
        },
    )
    assert synced["status"] == "completed", synced
    assert fake_instantly.leads_in(external_id) == []
    assert fake_instantly.campaign(external_id)["status"] == 2


def test_removing_exclusion_never_recreates_a_previously_owned_recipient(
    owned_campaign: tuple[str, str],
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_instantly: FakeInstantly,
) -> None:
    campaign_id, external_id = owned_campaign
    for revision, exclusions in [(1, ["priya@acme.com"]), (2, [])]:
        requested(
            fake_openai,
            rpc,
            "UpdateCampaign",
            {
                "action": "revise",
                "campaign_id": campaign_id,
                "expected_revision": revision,
                "changes": {"exclusions": exclusions},
            },
        )
        synced = requested(
            fake_openai,
            rpc,
            "EditInstantlyCampaignQueue",
            {
                "campaign_id": campaign_id,
                "expected_revision": revision + 1,
            },
        )
        if exclusions:
            assert synced["status"] == "completed", synced
        else:
            assert "never recreate" in synced["error"]
    assert fake_instantly.leads_in(external_id) == []
    assert len([r for r in fake_instantly.requests if r.path.endswith("/leads/add")]) == 1


def test_confirmed_recipient_additions_survive_a_later_settings_failure(
    owned_campaign: tuple[str, str],
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_instantly: FakeInstantly,
) -> None:
    campaign_id, external_id = owned_campaign
    listed_id = buyers(
        Prospect(name="Alex", company="Beta", email="alex@beta.com", email_status="verified")
    )
    requested(
        fake_openai,
        rpc,
        "UpdateCampaign",
        {
            "action": "revise",
            "campaign_id": campaign_id,
            "expected_revision": 1,
            "changes": {"prospect_list_id": listed_id, "desired_count": 2},
        },
    )
    for row in (1, 2):
        requested(
            fake_openai,
            rpc,
            "UpdateCampaignPerson",
            {
                "action": "draft",
                "campaign_id": campaign_id,
                "expected_revision": 2,
                "person_id": f"{listed_id}:{row}",
                "sequence_step_id": "intro",
                "subject": "A question",
                "body": f"Hello buyer {row}",
            },
        )
    path = f"/api/v2/campaigns/{external_id}"
    fake_instantly.fail("PATCH", path, 400, "Temporary settings refusal")
    failed = requested(
        fake_openai,
        rpc,
        "EditInstantlyCampaignQueue",
        {
            "campaign_id": campaign_id,
            "expected_revision": 2,
        },
    )
    assert failed["status"] == "failed", failed
    assert fake_instantly.leads_in(external_id) == ["priya@acme.com", "alex@beta.com"]
    fake_instantly.recover("PATCH", path)
    requested(
        fake_openai,
        rpc,
        "UpdateCampaign",
        {
            "action": "revise",
            "campaign_id": campaign_id,
            "expected_revision": 2,
            "changes": {"name": "Recovered provider introductions"},
        },
    )
    synced = requested(
        fake_openai,
        rpc,
        "EditInstantlyCampaignQueue",
        {
            "campaign_id": campaign_id,
            "expected_revision": 3,
        },
    )
    assert synced["status"] == "completed", synced
    assert len([r for r in fake_instantly.requests if r.path.endswith("/leads/add")]) == 2
    assert len([r for r in fake_instantly.requests if r.path.endswith("/activate")]) == 1
