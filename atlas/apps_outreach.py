"""The outreach apps of the apps table (`atlas.apps`), on the Connectors page's Outreach shelf after
Atlas's own Instantly: Smartlead, through its API with the user's key."""

from atlas.apps_entry import ApiRoute, App, CampaignStatus, KeyCheck, KeyHelp, LaunchAction

# People added while a campaign is a draft, paused or stopped get nothing until it starts; one
# COMPLETED sends to people added later.
_SENDING = CampaignStatus(
    "getCampaign",
    campaign="campaign_id",
    status="status",
    quiet=("DRAFTED", "DRAFT", "PAUSED", "STOPPED", "ARCHIVED"),
    name="name",
)

OUTREACH_APPS: tuple[App, ...] = (
    App(
        id="smartlead",
        name="Smartlead",
        what="Your campaigns, their leads and replies",
        shelf="outreach",
        # Smartlead's mailbox reads hold each mailbox's SMTP and IMAP passwords and OAuth tokens.
        route=ApiRoute(
            "https://server.smartlead.ai/api/v1",
            hosts=("server.smartlead.ai",),
            auth="api_key",
            withheld=(
                *("password", "smtp_password", "imap_password"),
                *("token", "access_token", "refresh_token", "api_key"),
            ),
        ),
        connects_by="key",
        reads="your campaigns, their leads, replies and numbers, your mailboxes and lead lists",
        may_change=(
            "Changes you ask for to your campaigns, leads and replies; starting a campaign, or"
            " adding leads to one that is sending, only on your yes"
        ),
        # A key says nothing of whose it is: Smartlead keeps one connection.
        who_signed_in=None,
        key_help=KeyHelp(
            words="In Smartlead, open Settings from your profile picture, then API Keys. Generate"
            " a key, copy it and paste it here. Smartlead's API needs its Pro plan or above.",
            link="https://app.smartlead.ai",
        ),
        # Listing the user's campaigns, which costs nothing.
        key_check=KeyCheck("getCampaigns"),
        switched_off=(
            "Smartlead's Terms: 3.4(e) bars automated tools other than Smartlead's own, as 11.3(g)"
            " does, and its Fair Use Policy (4) allows no shared access without Smartlead's"
            " written consent (old Atlas's terms review, 2026-09-29)."
        ),
        # Smartlead's plan pays for everything: nothing spends credits.
        free=(
            *("getCampaigns", "getCampaign", "getCampaignSequences", "getCampaignEmailAccounts"),
            "getCampaignPromptTemplate",
            *("getCampaignStatistics", "getCampaignAnalytics", "getCampaignAnalyticsByDate"),
            *("getCampaignTopLevelAnalyticsByDate", "getCampaignLeadStatistics"),
            *("getCampaignMailboxStatistics", "getCampaignSequenceAnalytics", "getOverallStats"),
            *("getDayWiseStats", "getDayWiseStatsBySentTime", "getDayWisePositiveReplyStats"),
            *("getPositiveReplyStatsBySentTime", "getCampaignPerformance"),
            *("getCampaignResponseStats", "getCampaignStatusStats", "getFollowUpReplyRate"),
            *("getLeadToReplyTime", "getLeadsTakenForFirstReply", "getLeadStats"),
            *("getLeadCategoryResponse", "getMailboxOverallStats", "getDomainHealth"),
            *("getMailboxHealth", "getProviderPerformance", "getTeamBoardStats"),
            *("getCampaignLeads", "searchCampaignLeads", "exportCampaignLeads", "getLeadByEmail"),
            *("getLead", "getLeadCampaignOverview", "getLeadSequenceDetails"),
            *("getLeadMessageHistory", "getAllLeadsActivities", "getLeadCategories"),
            *("getLeadNotes", "getLeadTasks", "getLeadTags", "getBlockList"),
            *("getInboxReplies", "getUnreadReplies", "getSentEmails", "getImportantEmails"),
            *("getScheduledEmails", "getReminderEmails", "getSnoozedEmails", "getArchivedEmails"),
            *("getAssignedToMe", "getCustomViewEmails", "getUntrackedReplies", "getInboxItem"),
            "getReplyStatus",
            *("getLeadLists", "getLeadList", "getEmailAccounts", "getEmailAccount"),
            *("getEmailAccountByEmail", "getWarmupStats", "getTags", "getEmailAccountTagsByEmail"),
        ),
        changes=("assignCampaignTeamMember", "assignLeadTeamMember"),
        # Turning warm-up on sends automated email from the user's own mailbox.
        never=(
            *("deleteCampaign", "deleteLeadFromCampaign", "deleteLeadCategory", "deleteLeadList"),
            *("deleteEmailAccount", "removeTagFromLead", "removeFromBlockList"),
            *("removeEmailAccountsFromCampaign", "removeTagsFromCampaigns"),
            *("removeTagsFromEmailAccounts", "unsuspendEmailAccount"),
            *("addSmtpEmailAccount", "addOauthEmailAccount"),
            *("updateWarmupSettings", "sendWarmupUnblockOtp", "verifyWarmupUnblockOtp"),
            *("bulkUpdateEmailAccountConfig", "suspendEmailAccount"),
        ),
        never_words=("warmup",),
        # Adding leads to a sending campaign emails them, so Atlas reads its status first.
        launches=(
            LaunchAction("startCampaign", campaign="campaign_id", named_by=_SENDING),
            LaunchAction(
                "addLeadsToCampaign",
                campaign="campaign_id",
                people=("lead_list",),
                while_sending=_SENDING,
                named_by=_SENDING,
            ),
            LaunchAction(
                "resumeLead",
                campaign="campaign_id",
                people=("lead_id",),
                while_sending=_SENDING,
                named_by=_SENDING,
            ),
            LaunchAction(
                "resumePausedLead",
                campaign="campaign_id",
                people=("email_lead_map_id",),
                while_sending=_SENDING,
                named_by=_SENDING,
            ),
            LaunchAction(
                "pushLeadToSubsequence",
                campaign="sub_sequence_id",
                people=("email_lead_map_id",),
                called="subsequence",
                while_sending=_SENDING,
            ),
        ),
    ),
)
