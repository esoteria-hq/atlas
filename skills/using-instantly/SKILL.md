---
name: using-instantly
description: "When the user wants Instantly work: building or editing a campaign, adding leads, launching, pausing or stopping it, replies, bounces and analytics, answering a reply, or fixing a running campaign's queue; launches and sends need the user's approval, read this before your first Instantly step."
---

# Using Instantly

Shared discovery exposes permitted campaigns/sequences, lead lists/labels, personalization,
schedules/limits, existing sender health, requested launch/pause/resume/stop, replies/messages,
bounces/opt-outs, analytics and blocklist maintenance. API keys, billing/purchases, workspace
administration, sending-account setup/changes and permanent deletion are excluded. Removing a
tag mapping or suppression entry is supported where discovered; never override a retained opt-out.

Load `using-sales-apis` and use `SearchAppActions` with `app: instantly` for the complete pinned
API catalogue, including leads/lists, labels/tags, replies, analytics, deliverability and account
operations. Pass path/query fields under `parameters` and request data under `body` to
`RunAppAction`. These general calls can address existing workspace records; new mutations wait
for exact review and can send, enroll people, change account settings or spend vendor credits.
The Instantly convenience tools below retain their narrower owned-campaign rules. Neither
route overrides exclusions, requested scope, actual account permissions or a retained campaign's
dispatcher. Do not use a general API call to bypass campaign Stop or revision checks.

1. Use ListInstantlyCampaigns and ListInstantlyReplies for existing reads, SearchInstantlyMethods for other supported methods and inspect exact schemas before calling them.
2. Use CreateInstantlyCampaign for a draft and LaunchInstantlyCampaign only for an explicitly requested launch. Atlas-owned campaign checks, sender settings, sequence, schedule and exclusions still apply.
3. Provider acceptance/active status is not delivery. Keep stop-on-reply and opt-out behavior explicit; reading a reply is not proof follow-ups stopped.
4. For a retained Atlas campaign, use LaunchCampaign for current personalized drafts and explicit sender/window, CheckCampaignMailbox for authenticated outcomes, and UpdateCampaign for pause/resume/Stop. Keep actual payload variables distinct from write custom_variables and verify exact roster, sequence, sender, window, CC/BCC and reply-stop before activation.
5. A correction pauses the bound queue. Prepare only changed remaining drafts and use EditInstantlyCampaignQueue: update existing lead variables without resetting progress, remove only owned excluded/suppressed queue entries, and add only new eligible identities. Existing step IDs stay fixed after acceptance. This scoped correction does not enable generic deletion of unrelated provider records. Resume needs current sending scope; unknown receipts cannot replay.
6. Reconcile uncertain activation before retry and retain workspace/campaign identity. A change to an unowned campaign remains unsupported where its connector says so.

Honor the user's chosen account/provider, use current tool schemas and obey runtime permission/outcome checks. Multiple workflow results need separate evidence; missing capability stays missing. The user's own credits are not Atlas dollar charges. Atlas's own service can do a step this tool can't, or has no credits left for, only where it is offered for this user, on a Quote card, never as a silent replacement. Atlas mailboxes are Atlas's own, never this connection.

Honor the connected account's `crm_recording=yes` setting: do not add an automatic native CRM recorder unless the user explicitly chooses a CRM. With an explicit selected native CRM, `CheckCampaignMailbox` records actual owned provider events and observed senders using `RecordCampaignInCrm`; aggregate accepted counts alone do not prove a sent message. CRM-only selection edits preserve the running queue.

Load using-connected-apps for shared account and outcome rules, and read references/workflows.md for the provider task procedure.
