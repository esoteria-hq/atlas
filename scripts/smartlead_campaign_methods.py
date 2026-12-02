"""Smartlead's campaign methods as `build_smartlead_catalogue.py` writes its catalogue: campaigns
and their steps, settings and statuses, each campaign's numbers and the account's analytics; and
`method`, which every method of the catalogue is written with."""

import re

from catalogue_steps import Json

# What each path parameter is, by its name; a method names its own where the name says too little.
IDS = {
    "campaign_id": "the campaign's id (getCampaigns)",
    "campaignId": "the campaign's id (getCampaigns)",
    "lead_id": "the lead's id (getCampaignLeads, getLeadByEmail)",
    "leadId": "the lead's id (getCampaignLeads, getLeadByEmail)",
    "lead_map_id": "the lead's id in that campaign, its campaign_lead_map_id (getCampaignLeads)",
    "leadMapId": "the lead's id in a campaign, its campaign_lead_map_id (getCampaignLeads)",
    "email_account_id": "the mailbox's id (getEmailAccounts)",
    "account_id": "the mailbox's id (getEmailAccounts)",
    "template_id": "the prompt template's id (getCampaignPromptTemplate)",
    "category_id": "the custom category's id (getLeadCategories)",
    "tagMappingId": "the tag's mapping to the lead, not the tag's id (getLeadTags)",
}
PAGE = {"offset": "integer: where the page starts, 0 first", "limit": "integer: how many"}
# The window and filters every account-wide analytics read takes.
_WINDOW = {
    "start_date": "string: the first day, YYYY-MM-DD",
    "end_date": "string: the last day, YYYY-MM-DD",
    "timezone": "string: an IANA time zone, such as America/New_York (UTC when left out)",
    "campaign_ids": "string: campaign ids separated by commas (every campaign when left out)",
}
_WINDOW_NEEDS = ("start_date", "end_date")
_FULL = {"full_data": "string: true for the whole data set", **PAGE}


def method(
    method_id: str,
    http_method: str,
    path: str,
    about: str,
    *,
    query: Json | None = None,
    body: Json | None = None,
    required: tuple[str, ...] = (),
    ids: Json | None = None,
    reads: bool | None = None,
    sends: Json | None = None,
    hints: str = "",
) -> Json:
    """A method of the catalogue: its path parameters (each a whole number), its query parameters
    (`required` among them), its body's fields, and the body fields it always sends."""
    named = {**IDS, **(ids or {})}
    parameters: Json = {
        name: {"in": "path", "type": "integer", "required": True, "about": named[name]}
        for name in re.findall(r"\{(\w+)\}", path)
    }
    for name, described in (query or {}).items():
        kind, _, words = described.partition(": ")
        parameters[name] = {"in": "query", "type": kind, "required": name in required}
        parameters[name] |= {"about": words} if words else {}
    entry: Json = {
        "id": method_id,
        "method": http_method,
        "path": path,
        "family": "",
        "about": about,
        "parameters": parameters,
        "reads": http_method == "GET" if reads is None else reads,
    }
    return entry | {
        key: value for key, value in (("body", body), ("sends", sends), ("hints", hints)) if value
    }


def _analytics(method_id: str, path: str, about: str, *, extra: Json | None = None) -> Json:
    """An account-wide analytics read over a window of days."""
    query = {**_WINDOW, **(extra or {})}
    return method(method_id, "GET", path, about, query=query, required=_WINDOW_NEEDS)


def _status(method_id: str, status: str, about: str) -> Json:
    """One of a campaign's statuses, sent whatever the call says."""
    path = "/campaigns/{campaign_id}/status"
    return method(method_id, "POST", path, about, sends={"status": status})


CAMPAIGNS: tuple[Json, ...] = (
    method(
        "getCampaigns",
        "GET",
        "/campaigns/",
        "List every campaign: its id, name, status (DRAFTED, ACTIVE, PAUSED, STOPPED, ARCHIVED,"
        " COMPLETED), schedule and sending limits. Start here for any campaign question.",
        query={"include_tags": "boolean: true adds each campaign's tags"},
        hints="my campaigns sequences outreach",
    ),
    method(
        "getCampaign",
        "GET",
        "/campaigns/{campaign_id}",
        "One campaign: its status, schedule, tracking and stop settings and sending limits.",
        query={"include_tags": "boolean: true adds its tags"},
    ),
    method(
        "getCampaignSequences",
        "GET",
        "/campaigns/{campaign_id}/sequences",
        "A campaign's email steps in order: each one's subject, body, variants and delay.",
        hints="emails steps follow-ups",
    ),
    method(
        "getCampaignEmailAccounts",
        "GET",
        "/campaigns/{campaign_id}/email-accounts",
        "The mailboxes a campaign sends from.",
        query={"include_tags": "boolean: true adds each mailbox's tags"},
        hints="sending accounts senders",
    ),
    method(
        "getCampaignPromptTemplate",
        "GET",
        "/campaigns/{campaign_id}/prompt-template",
        "The AI prompt and lead categories a campaign sorts its replies with.",
    ),
    method(
        "createCampaign",
        "POST",
        "/campaigns/create",
        "Make a new campaign. Smartlead makes it DRAFTED, with no leads, steps or mailboxes, and"
        " it sends nothing until it is started.",
        body={"name": "string: its name (Untitled Campaign when left out)"},
    ),
    method(
        "duplicateCampaign",
        "POST",
        "/campaigns/{campaign_id}/duplicate",
        "Copy a campaign with its steps and settings, without its leads. The copy is DRAFTED and"
        " sends nothing until it is started.",
        body={"duplicate_sub_sequence": "boolean: true copies its subsequences too"},
    ),
    method(
        "createSubsequence",
        "POST",
        "/campaigns/create-subsequence",
        "Make a subsequence: a child campaign a parent campaign's leads move into when what they"
        " do matches its conditions.",
        body={
            "parent_campaign_id": "integer: the parent campaign's id (required)",
            "name": "string: its name",
            "conditionEvents": "array: each {eventType: OPEN_AN_EMAIL, CLICK_ON_AN_EMAIL_LINK,"
            " REPLY_AN_EMAIL, REPLY_MESSAGE_BODY_TEXT or CATEGORY, categoryId for CATEGORY, text"
            " for REPLY_MESSAGE_BODY_TEXT}",
        },
    ),
    _status(
        "startCampaign",
        "START",
        "Start a campaign, or resume a paused one: its leads get its emails on its schedule.",
    ),
    _status("pauseCampaign", "PAUSED", "Pause a campaign: it sends nothing until it is resumed."),
    _status(
        "stopCampaign",
        "STOPPED",
        "Stop a campaign for good: it never sends again, and Smartlead can't restart it.",
    ),
    method(
        "updateCampaignSettings",
        "POST",
        "/campaigns/{campaign_id}/settings",
        "Change a campaign's name, tracking, when it stops emailing a lead, its unsubscribe text,"
        " plain text, follow-up share, and out-of-office and AI categorisation settings.",
        body={
            "name": "string",
            "track_settings": "array: the tracking to switch off: DONT_EMAIL_OPEN,"
            " DONT_LINK_CLICK, DONT_REPLY_TO_AN_EMAIL",
            "stop_lead_settings": "string: CLICK_ON_A_LINK or OPEN_AN_EMAIL (a reply always"
            " stops it)",
            "unsubscribe_text": "string",
            "send_as_plain_text": "boolean",
            "force_plain_text": "boolean",
            "follow_up_percentage": "integer: 0 to 100",
            "enable_ai_esp_matching": "boolean: match each lead to the best mailbox",
            "auto_pause_domain_leads_on_reply": "boolean: pause the leads at a company once one"
            " of them replies",
            "bounce_autopause_threshold": "string",
            "domain_level_rate_limit": "boolean",
            "out_of_office_detection_settings": "object: ignoreOOOasReply, autoReactivateOOO,"
            " reactivateOOOwithDelay (days), autoCategorizeOOO",
            "add_unsubscribe_tag": "boolean",
            "ai_categorisation_options": "array",
        },
    ),
    method(
        "updateCampaignSchedule",
        "POST",
        "/campaigns/{campaign_id}/schedule",
        "Set when a campaign sends: its days, hours, time zone and the minutes between emails.",
        body={
            "schedule": "object: timezone (IANA), days ([1, 2, 3, 4, 5] is Monday to Friday, 0"
            " Sunday), start_hour and end_hour (24-hour, 09:00), min_time_btw_emails (minutes)"
        },
    ),
    method(
        "updateCampaignSequences",
        "POST",
        "/campaigns/{campaign_id}/sequences",
        "Write a campaign's email steps: each step's subject, body and delay. A step with its id"
        " changes that step; one without is new.",
        body={
            "sequences": "array: each {id (to change a step), seq_number, subject (empty to"
            " reply in the thread), email_body (HTML, {{first_name}} and the like),"
            " seq_delay_details: {delay_in_days}}"
        },
    ),
    method(
        "addEmailAccountsToCampaign",
        "POST",
        "/campaigns/{campaign_id}/email-accounts",
        "Send a campaign from these mailboxes too.",
        body={"email_account_ids": "array: the mailboxes' ids (getEmailAccounts)"},
    ),
    method(
        "addEmailAccountsToCampaignByTag",
        "POST",
        "/campaigns/{campaign_id}/email-accounts/by-tag",
        "Send a campaign from every mailbox carrying these tags too.",
        body={
            "tag_ids": "array: the tags' ids (getTags)",
            "only_connected": "boolean: true leaves out mailboxes whose connection failed",
        },
    ),
    method(
        "removeEmailAccountsFromCampaign",
        "DELETE",
        "/campaigns/{campaign_id}/email-accounts",
        "Stop a campaign sending from these mailboxes.",
    ),
    method(
        "reallocateMailboxes",
        "POST",
        "/campaigns/{campaign_id}/reallocate-mailboxes",
        "Move a campaign's leads off mailboxes taken out of it onto the mailboxes it sends from.",
        body={"from_email_account_ids": "array: only the leads on these mailboxes"},
    ),
    method(
        "addTagsToCampaigns",
        "POST",
        "/campaigns/tags",
        "Tag campaigns.",
        body={"campaignIds": "array: 1 to 100 campaign ids", "tagIds": "array: 1 to 100 tag ids"},
    ),
    method("removeTagsFromCampaigns", "DELETE", "/campaigns/tags", "Take tags off campaigns."),
    method(
        "moveCampaignsToFolder",
        "POST",
        "/campaigns/update-folder",
        "Move campaigns into a folder, or out of theirs.",
        body={
            "campaign_ids": "array: 1 to 200 campaign ids",
            "folder_id": "integer: the folder, or null to take them out of theirs",
        },
    ),
    method(
        "updateSpintaxDistributionMode",
        "POST",
        "/campaigns/spintax-distribution-mode",
        "Set how a campaign spreads its spintax variations across its leads.",
        body={"campaignId": "integer", "spintaxDistributionMode": "integer: as Smartlead's docs"},
    ),
    method(
        "assignCampaignTeamMember",
        "POST",
        "/campaigns/{campaign_id}/team-member",
        "Make a teammate responsible for a campaign, or nobody.",
        body={"teamMemberId": "integer: the teammate's id, or null for nobody"},
    ),
    method(
        "createCampaignPromptTemplate",
        "POST",
        "/campaigns/{campaign_id}/prompt-template",
        "Give a campaign an AI prompt sorting its replies into lead categories.",
        body={"prompt_content": "string: the prompt", "categories": "array: lead category ids"},
    ),
    method(
        "updateCampaignPromptTemplate",
        "PATCH",
        "/campaigns/{campaign_id}/prompt-template/{template_id}",
        "Change a campaign's reply-sorting prompt, its categories, or whether it is on.",
        body={"prompt_content": "string", "categories": "array", "is_active": "boolean"},
    ),
    method(
        "sendTestEmail",
        "POST",
        "/campaigns/{campaign_id}/send-test-email",
        "Send one step of a campaign as a test, filled in with a lead's details. Without"
        " customEmailAddress it goes to that lead themselves.",
        body={
            "leadId": "integer: the lead whose details fill it in (required)",
            "sequenceNumber": "integer: the step, 1 first (required)",
            "customEmailAddress": "string: the address the test goes to",
            "selectedEmailAccountId": "integer: the mailbox it goes from",
        },
    ),
    method(
        "replyToLead",
        "POST",
        "/campaigns/{campaign_id}/reply-email-thread",
        "Send a reply in a lead's thread, from the campaign's mailbox: it emails them.",
        body={
            "email_stats_id": "string: the stats_id of the message replied to (required;"
            " getLeadMessageHistory)",
            "email_body": "string: the reply, HTML (required)",
            "reply_message_id": "string: the Message-ID of the message replied to",
            "reply_email_time": "string: when that message came",
            "reply_email_body": "string: that message's body",
            "to_email": "string: who it goes to (the lead when left out)",
            "to_first_name": "string",
            "to_last_name": "string",
            "cc": "string: addresses separated by commas",
            "bcc": "string: addresses separated by commas",
            "add_signature": "boolean",
            "scheduled_time": "string: when to send it, ISO 8601 (at once when left out)",
        },
        hints="answer respond write back",
    ),
    method(
        "forwardEmail",
        "POST",
        "/campaigns/{campaign_id}/forward-email",
        "Forward a campaign's email to other people.",
        body={
            "message_id": "string: the Message-ID of the email (required)",
            "stats_id": "string: its stats_id (required)",
            "to_emails": "string: who it goes to, separated by commas (required)",
            "forward_email_body": "string: words above the forwarded email",
            "forward_email_subject": "string",
            "cc_emails": "string",
            "bcc_emails": "string",
        },
    ),
    method(
        "deleteCampaign",
        "DELETE",
        "/campaigns/{campaign_id}",
        "Permanently and irreversibly delete a campaign with everything in it.",
    ),
)

CAMPAIGN_NUMBERS: tuple[Json, ...] = (
    method(
        "getCampaignStatistics",
        "GET",
        "/campaigns/{campaign_id}/statistics",
        "Every email a campaign sent, each with whether it was opened, clicked, replied to,"
        " bounced or unsubscribed from.",
        query={
            **PAGE,
            "email_sequence_number": "integer: one step, 1 to 20",
            "email_status": "string: opened, clicked, replied, unsubscribed or bounced",
            "sent_time_start_date": "string: sent after, ISO 8601",
            "sent_time_end_date": "string: sent before, ISO 8601",
        },
    ),
    method(
        "getCampaignAnalytics",
        "GET",
        "/campaigns/{campaign_id}/analytics",
        "A campaign's numbers: leads, sent, opened, clicked, replied, bounced, unsubscribed.",
        hints="stats performance results how is it doing",
    ),
    method(
        "getCampaignAnalyticsByDate",
        "GET",
        "/campaigns/{campaign_id}/analytics-by-date",
        "A campaign's numbers over a window of days.",
        query={
            "start_date": "string: YYYY-MM-DD",
            "end_date": "string: YYYY-MM-DD",
            "time_zone": "string: IANA (UTC when left out)",
        },
        required=_WINDOW_NEEDS,
    ),
    method(
        "getCampaignTopLevelAnalyticsByDate",
        "GET",
        "/campaigns/{campaign_id}/top-level-analytics-by-date",
        "A campaign's headline numbers over a window of days.",
        query={"start_date": "string: YYYY-MM-DD", "end_date": "string: YYYY-MM-DD"},
        required=_WINDOW_NEEDS,
    ),
    method(
        "getCampaignLeadStatistics",
        "GET",
        "/campaigns/{campaign_id}/leads-statistics",
        "Each lead of a campaign with where they are in it and what they did. Smartlead allows"
        " 10 of these a minute.",
        query={
            "offset": "integer",
            "limit": "integer: at most 100",
            "event_time_gt": "string: only leads with something since, YYYY-MM-DD",
        },
    ),
    method(
        "getCampaignMailboxStatistics",
        "GET",
        "/campaigns/{campaign_id}/mailbox-statistics",
        "How each mailbox of a campaign did: sent, opened, replied, bounced.",
        query={
            "offset": "integer",
            "limit": "integer: 1 to 20",
            "start_date": "string: YYYY-MM-DD, with end_date",
            "end_date": "string: YYYY-MM-DD, with start_date",
            "time_zone": "string: IANA",
        },
    ),
    method(
        "getCampaignSequenceAnalytics",
        "GET",
        "/campaigns/{campaign_id}/sequence-analytics",
        "How each step and variant of a campaign did, with its rates, over a window.",
        query={
            "start_date": "string: ISO 8601",
            "end_date": "string: ISO 8601",
            "time_zone": "string: IANA (UTC when left out)",
        },
        required=_WINDOW_NEEDS,
    ),
    _analytics(
        "getOverallStats",
        "/analytics/overall-stats-v2",
        "Every campaign's numbers together over a window: sent, opened, clicked, replied,"
        " positive replies, bounced.",
    ),
    _analytics("getDayWiseStats", "/analytics/day-wise-overall-stats", "Those numbers day by day."),
    _analytics(
        "getDayWiseStatsBySentTime",
        "/analytics/day-wise-overall-stats-by-sent-time",
        "Those numbers day by day, by when each email was sent (timezone required).",
    ),
    _analytics(
        "getDayWisePositiveReplyStats",
        "/analytics/day-wise-positive-reply-stats",
        "Positive replies day by day.",
    ),
    _analytics(
        "getPositiveReplyStatsBySentTime",
        "/analytics/day-wise-positive-reply-stats-by-sent-time",
        "Positive replies day by day, by when each email was sent (timezone required).",
    ),
    _analytics(
        "getCampaignPerformance",
        "/analytics/campaign/overall-stats",
        "Each campaign's numbers and rates over a window, side by side.",
        extra=_FULL,
    ),
    _analytics(
        "getCampaignResponseStats",
        "/analytics/campaign/response-stats",
        "Each campaign's replies over a window, by sentiment.",
        extra={"full_data": _FULL["full_data"]},
    ),
    method(
        "getCampaignStatusStats",
        "GET",
        "/analytics/campaign/status-stats",
        "How many campaigns are in each status.",
    ),
    _analytics(
        "getFollowUpReplyRate",
        "/analytics/campaign/follow-up-reply-rate",
        "Reply rates of the follow-up steps (2, 3, 4 and later).",
    ),
    _analytics(
        "getLeadToReplyTime",
        "/analytics/campaign/lead-to-reply-time",
        "How long leads take to reply after the first email.",
    ),
    _analytics(
        "getLeadsTakenForFirstReply",
        "/analytics/campaign/leads-take-for-first-reply",
        "How many leads are emailed, on average, before the first reply.",
    ),
    _analytics(
        "getLeadStats",
        "/analytics/lead/overall-stats",
        "Leads over a window by status and category.",
    ),
    _analytics(
        "getLeadCategoryResponse",
        "/analytics/lead/category-wise-response",
        "Replies over a window by lead category.",
    ),
    method(
        "getMailboxOverallStats",
        "GET",
        "/analytics/mailbox/overall-stats",
        "The health and numbers of every mailbox together.",
    ),
    _analytics(
        "getDomainHealth",
        "/analytics/mailbox/domain-wise-health-metrics",
        "Each sending domain's health over a window. Smartlead allows 10 of these a minute.",
        extra=_FULL,
    ),
    _analytics(
        "getMailboxHealth",
        "/analytics/mailbox/name-wise-health-metrics",
        "Each mailbox's health over a window: sent, replies, bounces.",
        extra={**_FULL, "is_bounced": "string: true or false"},
    ),
    _analytics(
        "getProviderPerformance",
        "/analytics/mailbox/provider-wise-overall-performance",
        "How Gmail, Outlook and other mailboxes did over a window.",
        extra={"full_data": _FULL["full_data"]},
    ),
    _analytics(
        "getTeamBoardStats",
        "/analytics/team-board/overall-stats",
        "How each teammate's campaigns did over a window.",
        extra={"full_data": _FULL["full_data"]},
    ),
)
