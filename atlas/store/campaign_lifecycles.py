"""The lifecycles of a campaign: the campaign itself, the receipts of what its operations did,
the CRM record each of its events keeps, and a provider pause of one of its revisions. Declared
as `atlas.store.lifecycles` declares the rest, and listed in its `DECLARED`."""

from typing import Literal, Never

from atlas.store.lifecycle import Lifecycle

type CampaignStatus = Literal["draft", "running", "paused", "stopped", "completed"]

type CampaignGroup = Literal["going", "not_going", "paused_or_stopped", "stopped_or_completed"]

# A campaign is made a draft (`campaigns.create`). `campaigns.revise` writes its own CASE, fenced
# on the plan's revision: a launched campaign whose outreach changed is paused, a completed one
# whose outreach changed runs again.
CAMPAIGNS = Lifecycle[CampaignStatus, CampaignGroup](
    table="campaigns",
    column="status",
    moves={
        # Its first send or prepared step (`campaign_operations.begin`); paused, resumed or
        # stopped (`campaigns.control`, `stop_tasks`, `pause_for_safety`, `revise`); nothing left
        # to do (`campaigns.finish_if_done`).
        "draft": ("running", "paused", "stopped", "completed"),
        "running": ("running", "paused", "stopped", "completed"),
        # Resumed (`control`); paused again by a changed plan (`revise`); stopped.
        "paused": ("running", "paused", "stopped"),
        # New outreach in its plan (`revise`, `control`); paused or stopped.
        "completed": ("running", "paused", "stopped"),
        # Stop can't be undone (`control` and `revise` refuse a stopped campaign).
        "stopped": (),
    },
    groups={
        # Its outreach may go on: neither paused, stopped nor completed.
        "going": ("draft", "running"),
        "not_going": ("paused", "stopped", "completed"),
        "paused_or_stopped": ("paused", "stopped"),
        "stopped_or_completed": ("stopped", "completed"),
    },
    starts=("draft",),
    # A draft waits on the user's launch and a paused campaign on their Resume, owed by nobody.
    rests=("draft", "paused", "stopped", "completed"),
    literals=("atlas.store.campaign_lifecycles.CampaignStatus",),
)

type CampaignOperationStatus = Literal["started", "completed", "failed", "uncertain", "waiting"]

type CampaignOperationGroup = Literal["unresolved", "not_completed", "to_reconcile"]

# A campaign operation's receipt begins started (`campaign_operations.begin`); a contact the CRM
# refused is begun again as a new receipt (`campaign_crm.claim_contact`).
CAMPAIGN_OPERATIONS = Lifecycle[CampaignOperationStatus, CampaignOperationGroup](
    table="campaign_operations",
    column="status",
    moves={
        # How its call ended (`campaign_operations.finish`); its card's send ended
        # (`settle_card`); a CRM contact found written by a fresh read
        # (`campaign_crm.reconcile_contact`).
        "started": ("completed", "failed", "uncertain", "waiting"),
        # Its card's send ended (`settle_card`).
        "waiting": ("completed", "failed", "uncertain"),
        # Its card's send ended (`settle_card`); found written (`reconcile_contact`).
        "uncertain": ("completed", "failed", "uncertain"),
        "failed": ("completed", "failed", "uncertain"),
        "completed": (),
    },
    groups={
        # Its effect isn't known yet: going, waiting on a card, or uncertain.
        "unresolved": ("started", "waiting", "uncertain"),
        "not_completed": ("started", "waiting", "uncertain", "failed"),
        # A CRM contact write a fresh read may show done: failed, uncertain, or left started.
        "to_reconcile": ("failed", "uncertain", "started"),
    },
    starts=("started",),
    # Started owes its call's end. Waiting waits on its card's yes; a fresh read may still settle
    # the rest.
    rests=("waiting", "completed", "failed", "uncertain"),
    literals=("atlas.store.campaign_lifecycles.CampaignOperationStatus",),
)

# A campaign event's CRM record keeps the status of the operation that last recorded it, written
# over by each try (`campaign_crm.mark`, an upsert): any status may follow any. Its row is
# (event_id, crm_account_key, email), so a move names the rest in `where`.
CAMPAIGN_CRM_EVENTS = Lifecycle[CampaignOperationStatus, Never](
    table="campaign_crm_events",
    column="status",
    key="event_id",
    moves={
        "started": ("started", "completed", "failed", "uncertain", "waiting"),
        "completed": ("started", "completed", "failed", "uncertain", "waiting"),
        "failed": ("started", "completed", "failed", "uncertain", "waiting"),
        "uncertain": ("started", "completed", "failed", "uncertain", "waiting"),
        "waiting": ("started", "completed", "failed", "uncertain", "waiting"),
    },
    groups={},
    starts=("started", "completed", "failed", "uncertain", "waiting"),
    # As its operation's.
    rests=("waiting", "completed", "failed", "uncertain"),
    literals=("atlas.store.campaign_lifecycles.CampaignOperationStatus",),
)

type CampaignControlStatus = Literal["started", "completed", "failed", "uncertain"]

# A provider pause for one revision of a campaign (`campaign_controls.pause`, its row
# (campaign_id, revision), so a move names the revision in `where`): begun started, and begun
# again over one that failed, is uncertain or was left started; never over a completed one.
CAMPAIGN_CONTROLS = Lifecycle[CampaignControlStatus, Never](
    table="campaign_controls",
    column="status",
    key="campaign_id",
    moves={
        "started": ("started", "completed", "failed", "uncertain"),
        "failed": ("started",),
        "uncertain": ("started",),
        "completed": (),
    },
    groups={},
    starts=("started",),
    rests=("completed", "failed", "uncertain"),
)
