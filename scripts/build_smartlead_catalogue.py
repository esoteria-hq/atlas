"""Builds atlas/integrations/catalogues/smartlead.json from Smartlead's API documentation
(`https://api.smartlead.ai/llms-full.txt` and each method's page under
`https://api.smartlead.ai/api-reference/`, read 2026-10-12), which publishes no OpenAPI
description: each method is written from its page, under the API's base
(`https://server.smartlead.ai/api/v1`), its leads, Master Inbox, lead lists and mailboxes below and
its campaigns and their numbers in `smartlead_campaign_methods.py`. Every call carries the rep's key
as the `api_key` query parameter, which Atlas adds itself (`ApiRoute.auth`), so no method names it.

A campaign's status is one method on Smartlead's side (`POST /campaigns/{id}/status`); here it is
three, each sending its own status (`sends`), so starting or resuming one waits on a launch card
while pausing or stopping one runs at once, and nothing the model passes can turn one into
another. Archiving a campaign is not one of them.

Left out: Smartlead's other hosts (SmartDelivery's placement tests, which send seed mail;
SmartProspect's contact reveals, which spend credits; Smart Senders' domain and mailbox orders;
SmartServers), webhooks (they send Smartlead's events to another address), its agency clients and
their API keys and logins, pushing a lead list into a campaign (its people can be a whole list or
every lead, which a launch card can't count), a bulk message history read whose path holds a
token, and one-off emails outside a campaign. Each method's `private_api_key` and `client_id`
arguments are left out too. What Atlas never does (deletes, adding mailboxes, warm-up switches)
stays in, for the apps table's sheet to name and refuse.

Run by hand when Smartlead's API changes (`uv run python scripts/build_smartlead_catalogue.py`),
and commit the result: Atlas never fetches anything at runtime.
"""

from catalogue_steps import CATALOGUES, Json, check_unique_ids, write_catalogue
from smartlead_campaign_methods import CAMPAIGN_NUMBERS, CAMPAIGNS, IDS, PAGE, method

SOURCE = "https://api.smartlead.ai/llms-full.txt"
OUT = CATALOGUES / "smartlead.json"

# The page and filters every Master Inbox list takes in its body.
_INBOX = {
    "offset": "integer: where the page starts, 0 first",
    "limit": "integer: how many, 1 to 20",
    "filters": "object: search (words, at most 30 characters), leadCategories {isAssigned,"
    " unassigned, categoryIdsIn, categoryIdsNotIn}, emailStatus (Opened, Clicked, Replied,"
    " Unsubscribed, Bounced, Accepted, Not Replied), campaignId (up to 5), emailAccountId (up to"
    " 10), campaignTeamMemberId, campaignTagId, replyTimeBetween [start, end] in ISO 8601",
    "sortBy": "string: REPLY_TIME_DESC (the default) or SENT_TIME_DESC",
}
_HISTORY = {"fetch_message_history": "boolean: true for each conversation's whole thread"}
_LEAD_FIELDS = {
    "email": "string: their email address (required, even when it doesn't change)",
    "first_name": "string",
    "last_name": "string",
    "company_name": "string",
    "phone_number": "string",
    "website": "string",
    "location": "string",
    "linkedin_profile": "string: their LinkedIn profile's address",
    "company_url": "string: their company's website",
    "custom_fields": "object: custom fields by name, at most 200, merged into those it has",
}
_LEAD_MAP = {"email_lead_map_id": "integer: the lead's campaign_lead_map_id in that campaign"}


def _inbox(method_id: str, path: str, about: str, *, history: bool = True, hints: str = "") -> Json:
    """A Master Inbox list: a page of conversations, read with a POST."""
    query = _HISTORY if history else None
    return method(method_id, "POST", path, about, query=query, body=_INBOX, reads=True, hints=hints)


LEADS: tuple[Json, ...] = (
    method(
        "getCampaignLeads",
        "GET",
        "/campaigns/{campaign_id}/leads",
        "A page of a campaign's leads, with each one's status and category.",
        query={
            "offset": "integer",
            "limit": "integer: 1 to 100",
            "status": "string: STARTED, INPROGRESS, COMPLETED, PAUSED or STOPPED",
            "lead_category_id": "integer",
            "emailStatus": "string: is_opened, is_clicked, is_replied, is_bounced or"
            " is_unsubscribed",
            "created_at_gt": "string: added after, ISO 8601",
            "last_sent_time_gt": "string: last emailed after, ISO 8601",
            "event_time_gt": "string: anything happened after, ISO 8601",
        },
        hints="people prospects contacts in a campaign",
    ),
    method(
        "searchCampaignLeads",
        "POST",
        "/campaigns/{campaignId}/leads/filter",
        "Find a campaign's leads by name or email words, status, category, step or mailbox.",
        body={
            "searchText": "string: words of their email or name, all of them matching",
            "limit": "integer: 1 to 100",
            "lastSeenLeadId": "integer: the lastSeenEclmId of the page before, for the next",
            "leadStatuses": "array: STARTED, INPROGRESS, COMPLETED, STOPPED, PAUSED, BLOCKED",
            "emailStatuses": "array: is_opened, is_clicked, is_bounced, is_replied,"
            " is_unsubscribed",
            "leadCategoryIds": "array: category ids, -1 for none",
            "emailAccountIds": "array: the mailboxes they are on",
            "sequenceNumbers": "array: the steps they are at",
        },
        reads=True,
        hints="find a person someone in a campaign",
    ),
    method(
        "exportCampaignLeads",
        "GET",
        "/campaigns/{campaign_id}/leads-export",
        "Every lead of a campaign with what they did, as CSV.",
    ),
    method(
        "getLeadByEmail",
        "GET",
        "/leads/",
        "A lead by their email address, with the campaigns they are in.",
        query={"email": "string: their email address"},
        required=("email",),
        hints="find someone look up a person",
    ),
    method("getLead", "GET", "/leads/{lead_id}", "A lead by their id."),
    method(
        "getLeadCampaignOverview",
        "GET",
        "/leads/{leadId}/campaign-overview",
        "A lead and every campaign they are in, with their status and step in each.",
    ),
    method(
        "getLeadSequenceDetails",
        "GET",
        "/leads/{leadMapId}/sequence-details",
        "Whether each step of a campaign was sent to a lead.",
        query={"campaignId": "integer"},
    ),
    method(
        "getLeadMessageHistory",
        "GET",
        "/campaigns/{campaign_id}/leads/{lead_id}/message-history",
        "Every email between a campaign and a lead, their replies included, each with its"
        " stats_id and Message-ID.",
        query={
            "event_time_gt": "string: only since, ISO 8601",
            "show_plain_text_response": "boolean: true adds each email's plain text",
        },
        hints="conversation thread replies emails",
    ),
    method(
        "getAllLeadsActivities",
        "GET",
        "/campaigns/all-leads-activities",
        "What leads did across every campaign: sends, opens, clicks, replies. Smartlead allows 10"
        " of these a minute.",
        query={
            "offset": "integer",
            "limit": "integer: 1 to 1000",
            "event_time_from": "string: ISO 8601 or YYYY-MM-DD",
            "event_time_to": "string: ISO 8601 or YYYY-MM-DD",
        },
    ),
    method(
        "getLeadCategories", "GET", "/leads/fetch-categories", "Every lead category, with its id."
    ),
    method(
        "getLeadNotes",
        "GET",
        "/crm/leads/notes/{id}",
        "A lead's notes.",
        ids={"id": IDS["lead_id"]},
    ),
    method(
        "getLeadTasks",
        "GET",
        "/crm/leads/tasks/{id}",
        "A lead's tasks.",
        ids={"id": IDS["lead_id"]},
    ),
    method(
        "getLeadTags",
        "GET",
        "/crm/leads/tags",
        "A lead's tags, each with its mapping's id; every tag there is without leadId.",
        query={"leadId": "integer"},
    ),
    method(
        "addLeadsToCampaign",
        "POST",
        "/campaigns/{campaign_id}/leads",
        "Add up to 400 leads to a campaign. Once it is sending, they get its emails on its"
        " schedule.",
        body={
            "lead_list": "array: up to 400, each {email (required), first_name, last_name,"
            " company_name, phone_number, website, location, linkedin_profile, company_url,"
            " custom_fields}",
            "settings": "object: ignore_global_block_list, ignore_unsubscribe_list,"
            " ignore_duplicate_leads_in_other_campaign, ignore_community_bounce_list (each false"
            " unless set), return_lead_ids",
        },
        hints="add people prospects enroll",
    ),
    method(
        "updateLead",
        "POST",
        "/campaigns/{campaign_id}/leads/{lead_id}/",
        "Change a lead's details everywhere they are; their fields fill in their next emails."
        " Smartlead refuses this while the lead's campaign is ACTIVE: say so, and offer to pause"
        " the campaign first.",
        body=_LEAD_FIELDS,
    ),
    method(
        "categorizeLeadInCampaign",
        "POST",
        "/campaigns/{campaign_id}/leads/{lead_id}/category",
        "Give a lead a category in a campaign (Interested, Meeting booked), or none.",
        body={
            "category_id": "integer: the category (getLeadCategories), or null for none",
            "pause_lead": "boolean: true pauses them too",
        },
    ),
    method(
        "pauseLead",
        "POST",
        "/campaigns/{campaign_id}/leads/{lead_id}/pause",
        "Pause a lead in a campaign: they get nothing more until resumed.",
    ),
    method(
        "resumeLead",
        "POST",
        "/campaigns/{campaign_id}/leads/{lead_id}/resume",
        "Resume a paused lead in a campaign: they get its next emails again.",
        body={"resume_lead_with_delay_days": "integer: days before their next email"},
    ),
    method(
        "markLeadComplete",
        "POST",
        "/campaigns/{campaign_id}/leads/{lead_map_id}/manual-complete",
        "Mark a lead done in a campaign: they get nothing more from it.",
    ),
    method(
        "unsubscribeLeadFromCampaign",
        "POST",
        "/campaigns/{campaign_id}/leads/{lead_id}/unsubscribe",
        "Unsubscribe a lead from one campaign.",
    ),
    method(
        "unsubscribeLeadEverywhere",
        "POST",
        "/leads/{lead_id}/unsubscribe",
        "Unsubscribe a lead from every campaign, now and later.",
    ),
    method(
        "updateLeadEmailAccount",
        "POST",
        "/campaigns/update-lead-email-account",
        "Change the mailbox a campaign emails a lead from.",
        body={
            "email_account_id": "integer: the mailbox (required)",
            "email_campaign_id": "integer: the campaign (required)",
            "email_lead_id": "integer: the lead (required)",
            "override_lead_email_account": "boolean",
        },
    ),
    method(
        "createLeadCategory",
        "POST",
        "/leads/categories",
        "Make a lead category of the rep's own.",
        body={
            "name": "string",
            "sentiment_type": "string: positive, negative or null",
            "colour_code": "string: such as #4CAF50",
        },
    ),
    method(
        "updateCustomLeadCategory",
        "PATCH",
        "/leads/categories/{category_id}",
        "Rename a lead category of the rep's own, or change its sentiment or colour.",
        body={"name": "string", "sentiment_type": "string", "colour_code": "string"},
    ),
    method(
        "addTagsToLead",
        "POST",
        "/crm/leads/tags",
        "Tag a lead.",
        body={"leadId": "integer: the lead", "tagIds": "array: the tags' ids"},
    ),
    method(
        "deleteLeadFromCampaign",
        "DELETE",
        "/campaigns/{campaign_id}/leads/{lead_id}",
        "Delete a lead from a campaign.",
    ),
    method(
        "deleteLeadCategory", "DELETE", "/leads/categories/{category_id}", "Delete a lead category."
    ),
    method(
        "removeTagFromLead", "DELETE", "/crm/leads/tags/{tagMappingId}", "Take a tag off a lead."
    ),
    method(
        "getBlockList",
        "GET",
        "/leads/get-domain-block-list",
        "The domains and addresses Smartlead never emails.",
        query={
            "offset": "integer",
            "limit": "integer: at most 1000",
            "filter_email_or_domain": "string: words of the domain or address",
        },
    ),
    method(
        "addToBlockList",
        "POST",
        "/leads/add-domain-block-list",
        "Never email these domains or addresses again.",
        body={"domain_block_list": "array: domains and addresses"},
    ),
    method(
        "removeFromBlockList",
        "DELETE",
        "/leads/delete-domain-block-list",
        "Take a domain or address off the block list.",
    ),
)

INBOX: tuple[Json, ...] = (
    _inbox(
        "getInboxReplies",
        "/master-inbox/inbox-replies",
        "The Master Inbox: leads' replies across every campaign, newest first.",
        hints="replies responses answers inbox",
    ),
    _inbox(
        "getUnreadReplies",
        "/master-inbox/unread-replies",
        "Replies not read yet.",
        hints="new replies unread",
    ),
    _inbox("getSentEmails", "/master-inbox/sent", "Emails sent across campaigns.", history=False),
    _inbox("getImportantEmails", "/master-inbox/important", "Conversations marked important."),
    _inbox("getScheduledEmails", "/master-inbox/scheduled", "Emails waiting to be sent."),
    _inbox(
        "getReminderEmails",
        "/master-inbox/reminders",
        "Conversations with a reminder set.",
        history=False,
    ),
    _inbox("getSnoozedEmails", "/master-inbox/snoozed", "Snoozed conversations."),
    _inbox("getArchivedEmails", "/master-inbox/archived", "Archived conversations."),
    _inbox("getAssignedToMe", "/master-inbox/assigned-me", "Conversations assigned to the rep."),
    _inbox(
        "getCustomViewEmails", "/master-inbox/views", "Conversations a saved view's filters find."
    ),
    method(
        "getUntrackedReplies",
        "GET",
        "/master-inbox/untracked-replies",
        "Replies Smartlead couldn't match to a campaign.",
        query={
            "limit": "integer: 1 to 100",
            "offset": "integer",
            "fetchBody": "boolean",
            "from_email": "string",
            "to_email": "string",
            "subject_line": "string",
        },
    ),
    method(
        "getInboxItem",
        "GET",
        "/master-inbox/{id}",
        "One Master Inbox conversation.",
        ids={"id": "its campaign_lead_map_id"},
    ),
    method(
        "getReplyStatus",
        "GET",
        "/master-inbox/reply-status",
        "Whether a reply sent from the Master Inbox was delivered.",
        query={"message_id": "string: the reply's Message-ID"},
        required=("message_id",),
    ),
    method(
        "changeReadStatus",
        "PATCH",
        "/master-inbox/change-read-status",
        "Mark a conversation read or unread.",
        body={**_LEAD_MAP, "read_status": "boolean: true read, false unread"},
    ),
    method(
        "ignoreReply",
        "PATCH",
        "/master-inbox/ignore-reply",
        "Stop counting a reply as one, or count it again.",
        body={"id": "string: the reply's stats_id", "ignore_reply": "boolean"},
    ),
    method(
        "categorizeLead",
        "PATCH",
        "/master-inbox/update-category",
        "Give a lead a category (Interested, Not interested), or none.",
        body={**_LEAD_MAP, "category_id": "integer: the category, or null for none"},
    ),
    method(
        "updateLeadRevenue",
        "PATCH",
        "/master-inbox/update-revenue",
        "Set the revenue a lead brought.",
        body={**_LEAD_MAP, "revenue": "number: in the account's currency"},
    ),
    method(
        "assignLeadTeamMember",
        "POST",
        "/master-inbox/update-team-member",
        "Assign a lead's conversation to a teammate.",
        body={**_LEAD_MAP, "team_member_id": "integer: the teammate's id"},
    ),
    method(
        "createLeadNote",
        "POST",
        "/master-inbox/create-note",
        "Add a note to a lead.",
        body={**_LEAD_MAP, "note_message": "string"},
    ),
    method(
        "createLeadTask",
        "POST",
        "/master-inbox/create-task",
        "Add a task for a lead.",
        body={
            **_LEAD_MAP,
            "name": "string",
            "description": "string",
            "priority": "string: LOW, MEDIUM or HIGH",
            "due_date": "string: ISO 8601",
        },
    ),
    method(
        "setLeadReminder",
        "POST",
        "/master-inbox/set-reminder",
        "Set a reminder on a lead's conversation.",
        body={
            **_LEAD_MAP,
            "email_stats_id": "string: the message's stats_id",
            "message": "string: what to be reminded of",
            "reminder_time": "string: ISO 8601",
        },
    ),
    method(
        "createSavedView",
        "POST",
        "/master-inbox/saved-views",
        "Save a Master Inbox view: a name for a set of filters.",
        body={"name": "string", "filters": "object: as getCustomViewEmails takes"},
    ),
    method(
        "associateUntrackedReply",
        "POST",
        "/master-inbox/untracked-replies/associate-to-lead",
        "Match an untracked reply to a campaign's lead.",
        body={
            "emailCampaignId": "integer",
            "leadMapId": "integer: the lead's campaign_lead_map_id",
            "untrackedReplyId": "string",
        },
    ),
    method(
        "blockDomains",
        "POST",
        "/master-inbox/block-domains",
        "Never email these domains again.",
        body={"domains": "array", "source": "string: manual, bounce, complaint or invalid"},
    ),
    method(
        "resumePausedLead",
        "PATCH",
        "/master-inbox/resume-lead",
        "Resume a paused lead in a campaign: they get its next emails again.",
        body={
            "campaign_id": "integer: the campaign (required)",
            **_LEAD_MAP,
            "resume_delay_days": "integer: days before their next email",
        },
    ),
    method(
        "pushLeadToSubsequence",
        "POST",
        "/master-inbox/push-to-subsequence",
        "Move a lead into a subsequence, which emails them on its schedule once it is sending.",
        body={
            **_LEAD_MAP,
            "sub_sequence_id": "integer: the subsequence's campaign id (required)",
            "sub_sequence_delay_time": "integer: seconds before it starts",
            "stop_lead_on_parent_campaign_reply": "boolean",
        },
    ),
)

LISTS: tuple[Json, ...] = (
    method(
        "getLeadLists",
        "GET",
        "/lead-list/",
        "The rep's lead lists.",
        query={
            "listName": "string: words of its name",
            "tagIds": "string: tag ids separated by commas",
            **PAGE,
        },
    ),
    method("getLeadList", "GET", "/lead-list/{id}", "One lead list.", ids={"id": "the list's id"}),
    method(
        "createLeadList",
        "POST",
        "/lead-list/",
        "Make a lead list (it sends nothing).",
        body={"listName": "string"},
    ),
    method(
        "updateLeadList",
        "PUT",
        "/lead-list/{id}",
        "Rename a lead list.",
        body={"listName": "string"},
        ids={"id": "the list's id"},
    ),
    method(
        "importLeadsToList",
        "POST",
        "/lead-list/{id}/import",
        "Add leads to a lead list (it sends nothing).",
        body={
            "leadList": "array: each {email, first_name, last_name, company_name and the rest}",
            "fileName": "string: a name for this import",
            "csvSettings": "object: ignoreGlobalBlockList",
        },
        ids={"id": "the list's id"},
    ),
    method(
        "copyOrMoveLeadsBetweenLists",
        "POST",
        "/leads/leads/push-between-lists",
        "Copy or move leads from one lead list to another.",
        body={
            "action": "string: copy or move",
            "leadIds": "array: the leads, or",
            "fromListId": "integer: every lead of this list",
            "toListId": "integer",
        },
    ),
    method(
        "assignTagsToLeadLists",
        "POST",
        "/lead-list/assign-tags",
        "Tag lead lists, or take tags off them.",
        body={"listIds": "array", "tagIds": "array", "removeTagIds": "array"},
    ),
    method(
        "deleteLeadList",
        "DELETE",
        "/lead-list/{id}",
        "Delete a lead list.",
        ids={"id": "the list's id"},
    ),
)

MAILBOXES: tuple[Json, ...] = (
    method(
        "getEmailAccounts",
        "GET",
        "/email-accounts/",
        "The rep's mailboxes: each one's daily limit, warm-up state and connection health.",
        query={
            "offset": "integer",
            "limit": "integer: 1 to 100",
            "isInUse": "string: true in campaigns, false not",
            "emailWarmupStatus": "string: ACTIVE or INACTIVE",
            "isSmtpSuccess": "string: true connected, false failed",
            "isWarmupBlocked": "string: true or false",
            "esp": "string: GMAIL, OUTLOOK or SMTP",
            "username": "string: words of its address",
            "fetch_campaigns": "string: true adds the campaigns each sends for",
        },
        hints="mailboxes sending accounts senders inboxes",
    ),
    method(
        "getEmailAccount",
        "GET",
        "/email-accounts/{email_account_id}/",
        "One mailbox: its limits, warm-up and connection.",
        query={"fetch_campaigns": "boolean: true adds the campaigns it sends for"},
    ),
    method(
        "getEmailAccountByEmail",
        "GET",
        "/email-accounts/fetch-email-account-details",
        "One mailbox by its address.",
        query={
            "email": "string: its address",
            "fetch_campaigns": "boolean",
            "fetch_tags": "boolean",
        },
        required=("email",),
    ),
    method(
        "getWarmupStats",
        "GET",
        "/email-accounts/{email_account_id}/warmup-stats",
        "A mailbox's warm-up over the last 7 days: sent, inbox and spam, day by day.",
        hints="warm-up warm up health reputation inbox placement",
    ),
    method("getTags", "GET", "/email-accounts/tags", "Every tag of the rep's, with its id."),
    method(
        "getEmailAccountTagsByEmail",
        "POST",
        "/email-accounts/tag-list",
        "The tags of these mailboxes, by their addresses.",
        body={"email_ids": "array: the mailboxes' addresses"},
        reads=True,
    ),
    method(
        "updateEmailAccount",
        "POST",
        "/email-accounts/{email_account_id}",
        "Change a mailbox's daily limit, sender name, tracking domain, BCC, signature or the"
        " minutes between its emails.",
        body={
            "max_email_per_day": "integer: warm-up and campaign emails together",
            "from_name": "string",
            "custom_tracking_url": "string: such as track.acme.com",
            "bcc": "string",
            "signature": "string: HTML",
            "time_to_wait_in_mins": "integer",
        },
    ),
    method(
        "reconnectFailedEmailAccounts",
        "POST",
        "/email-accounts/reconnect-failed-email-accounts",
        "Try reconnecting every mailbox whose connection failed.",
    ),
    method(
        "createTag",
        "POST",
        "/tags",
        "Make a tag.",
        body={"name": "string", "color": "string: such as #FF5733"},
    ),
    method(
        "updateTag",
        "POST",
        "/email-accounts/tag-manager",
        "Rename a tag or change its colour.",
        body={"id": "integer: the tag", "name": "string", "color": "string"},
    ),
    method(
        "assignTagsToEmailAccounts",
        "POST",
        "/email-accounts/tag-mapping",
        "Tag mailboxes.",
        body={"email_account_ids": "array: up to 25", "tag_ids": "array"},
    ),
    method(
        "removeTagsFromEmailAccounts", "DELETE", "/email-accounts/tag-mapping", "Untag mailboxes."
    ),
    method(
        "addSmtpEmailAccount", "POST", "/email-accounts/save", "Add a mailbox by SMTP and IMAP."
    ),
    method(
        "addOauthEmailAccount",
        "POST",
        "/email-accounts/save-oauth",
        "Add a Gmail or Outlook mailbox.",
    ),
    method(
        "updateWarmupSettings",
        "POST",
        "/email-accounts/{email_account_id}/warmup",
        "Switch a mailbox's warm-up on or off, or change it.",
    ),
    method(
        "bulkUpdateEmailAccountConfig",
        "POST",
        "/email-accounts/bulk-update-email-account-config",
        "Change many mailboxes' sending and warm-up settings at once.",
    ),
    method(
        "sendWarmupUnblockOtp",
        "POST",
        "/email-accounts/{account_id}/send-otp-email",
        "Email a code that unblocks a mailbox's warm-up.",
    ),
    method(
        "verifyWarmupUnblockOtp",
        "POST",
        "/email-accounts/{account_id}/verify-otp",
        "Unblock a mailbox's warm-up with its code.",
    ),
    method(
        "suspendEmailAccount",
        "PUT",
        "/email-accounts/suspend/{email_account_id}",
        "Stop a mailbox sending anything, warm-up included.",
    ),
    method(
        "unsuspendEmailAccount",
        "DELETE",
        "/email-accounts/unsuspend/{email_account_id}",
        "Let a suspended mailbox send again.",
    ),
    method(
        "deleteEmailAccount",
        "DELETE",
        "/email-accounts/{email_account_id}",
        "Delete a mailbox and take it out of every campaign.",
    ),
)

METHODS: tuple[Json, ...] = (*CAMPAIGNS, *CAMPAIGN_NUMBERS, *LEADS, *INBOX, *LISTS, *MAILBOXES)


def main() -> None:
    check_unique_ids(METHODS)
    if any("api_key" in entry["parameters"] for entry in METHODS):
        raise SystemExit("a method names api_key, which only Atlas sets")
    operations = sorted(METHODS, key=lambda entry: entry["id"])
    write_catalogue(OUT, {"source": SOURCE, "operations": operations})
    reading = sum(entry["reads"] for entry in operations)
    print(f"wrote {len(operations)} Smartlead methods ({reading} reads) to {OUT}")


if __name__ == "__main__":
    main()
