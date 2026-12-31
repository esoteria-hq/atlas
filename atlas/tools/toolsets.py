"""Named toolsets: concrete capabilities each kind of run may use before discovery assembly."""

from collections.abc import MutableMapping

from atlas.tools.code_local_exec import CODE_TOOLSET as _CODE
from atlas.tools.offered_toolsets import DIRECT_CHAT_EXCLUDED, OfferedToolsets
from atlas.tools.offered_toolsets import LOOKS_AT_THE_SCREEN as LOOKS_AT_THE_SCREEN
from atlas.tools.offered_toolsets import drives_the_screen as drives_the_screen
from atlas.tools.offered_toolsets import never_asks as never_asks
from atlas.tools.offered_toolsets import waits_on_the_user as waits_on_the_user
from atlas.tools.research_and_lookups import research_tools

ASK_USER_QUESTION = "AskUserQuestion"
BROWSER_ASK_USER = "RequestTakeOver"
REQUEST_USER_FORM = "RequestUserForm"
LEAVE_LOGIN_CARD = "LeaveLoginCard"
REPORT_ENVIRONMENT_PROBLEM = "ReportEnvironmentProblem"
REPORT_SIGNED_IN = "ReportSignedIn"
SHOW_INFO_CARDS = "ShowInfoCards"
RULE_PROPOSE = "ProposeRuleChange"
WRITING_FIRST = "SetWritingFirst"
# Everything else Atlas writes in the chat is private
# (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
SEND_TO_USER = "SendToUser"
SENT_UNFINISHED = "unfinished"
REACT_TO_MESSAGE = "ReactToMessage"
TALKS_IN_CHAT = (SEND_TO_USER, REACT_TO_MESSAGE)
SUBAGENT_TOOLS = frozenset({"Task", "CheckSubagent", "MessageSubagent", "StopSubagent"})
# Only when the user asks in their chat
# (docs/adr/2026-11-12-atlas-reads-the-users-coding-tool-setup-after-its-card.md).
READS_CODING_TOOL_SETUP = "FetchConnectedActivity"
# The main agent's alone, never a Subagent's
# (docs/adr/2026-11-07-atlas-hands-repository-work-to-coding-agents.md).
CODING_AGENT = "CodingAgent"
GET_DYNAMIC_TOOLS = "GetDynamicTools"
CALL_DYNAMIC_TOOL = "CallDynamicTool"
WEB_TOOLS = ("WebSearch", "WebFetch", "GetWeather")

ROLODEX_READS = (
    "ReadRolodexIndex",
    "SearchRolodex",
    "ReadRolodexFile",
    "ListRolodexLinks",
    "FindRolodexRoutes",
)
# Only runs the user's own words started change pages
# (docs/adr/2026-10-30-only-the-users-own-runs-and-the-reading-write-rolodex-pages.md).
ROLODEX_CHANGES = ("UpdateRolodex", "ListRolodexHistory")
ROLODEX_PAGES = (*ROLODEX_READS, *ROLODEX_CHANGES)
ROLODEX_NOTE = "LeaveRolodexNote"
# Each source is read by one job (docs/adr/2026-10-31-each-source-is-read-by-one-job.md), but
# Glances, which both hourly jobs read (docs/adr/2026-11-05-both-hourly-jobs-read-glances.md).
ROLODEX_READING = (
    "SearchEmailThreads",
    "ReadEmailThread",
    "ListCalendarEvents",
    "FindContacts",
    "SearchAppActions",
    "RunAppAction",
    "SearchSlack",
    "ReadSlackConversation",
    "ReadBriefTranscript",
    "SearchIMessages",
    "ReadIMessageConversation",
    "ListIMessageConversations",
    "ReadIMessageActivity",
    "ListChangedComputerDocuments",
    "ListMachines",
    "Read",
    "SearchComputerFiles",
    "ListComputerFolder",
    "ReadRolodexUpload",
    "SearchGlances",
    "ReadGlance",
    *ROLODEX_PAGES,
    "SettleRolodexNote",
    "SubmitUserFact",
    REPORT_ENVIRONMENT_PROBLEM,
)
ROLODEX_CHECK = (
    "ReadEmailThread",
    "ListCalendarEvents",
    *ROLODEX_READS,
    "UpdateRolodex",
    REPORT_ENVIRONMENT_PROBLEM,
)
SAVES_SKILLS = frozenset({"UpdateSkill"})


_CHAT = (
    "WriteCanvas",
    "EditCanvas",
    "ReadCanvas",
    "PreviewCanvas",
    "ListCanvases",
    "SetCanvasData",
    "SaveCanvasImage",
    "WriteDoc",
    "ReadDoc",
    "ListDocs",
    "GenerateImage",
    "DrawPicture",
    "GenerateVideo",
    "GenerateAudio",
    "ShareFile",
    "WriteDocument",
    "CheckDocument",
    "ReadBriefTranscript",
    "ReadMeetingTranscript",
    "Skill",
    "UpdateSkill",
    "RunSkillHelper",
    "TodoWrite",
    "UpdateOpenItems",
    "GetConnectorStatus",
    "SetConnectorInstructions",
    "ListVaultEntries",
    "AddToCart",
    "ViewCart",
    "RemoveFromCart",
    "UpsertDeliveryTracker",
    "CreateCommerceWatch",
    "RecordCommerceSaving",
    "LaunchCampaign",
    "CreateCampaignCrmNote",
    "RecordCampaignInCrm",
    "RetryCampaignCrmNote",
    "UpdateCampaignReply",
    "SearchCampaignOutcomes",
    "UpdateCampaign",
    "CheckCampaignMailbox",
    "SendCampaignMessage",
    "RunCampaignStep",
    "EditInstantlyCampaignQueue",
    "UpdateCampaignPerson",
    "ReadCampaign",
    ASK_USER_QUESTION,
    "Task",
    "CheckSubagent",
    "MessageSubagent",
    "StopSubagent",
    "UpdateMemory",
    "RecallMemory",
    "ReadReferences",
    "UpdateReference",
    "SearchPastChats",
    "ReadTranscript",
    "ReadTrail",
    # Kept on the user's server
    # (docs/adr/2026-11-05-glances-are-kept-on-the-users-server.md).
    "SearchGlances",
    "ReadGlance",
    "SearchPublishedFiles",
    "ReadRetainedSource",
    *ROLODEX_READS,
    ROLODEX_NOTE,
    "SearchEmailThreads",
    "ReadEmailThread",
    "DraftExternalMessage",
    "SendEmail",
    "ListCalendarEvents",
    "FindFreeTime",
    "EditCalendarEvent",
    "SearchConnectedFiles",
    "ReadConnectedFile",
    "FindContacts",
    "SearchSlack",
    "ReadSlackConversation",
    "FindSlackPeopleAndChannels",
    "SendSlackMessage",
    "EditSlackMessage",
    "DeleteSlackMessage",
    "ReactToSlackMessage",
    "SetSlackStatus",
    "ReadLinearIssue",
    "SearchLinear",
    "ReadLinearProject",
    "ListLinearComments",
    "CreateLinearIssue",
    "EditLinearIssue",
    "CreateLinearComment",
    "CreateLinearProject",
    "EditLinearProject",
    "ReadFigmaFile",
    "ListFigmaFileItems",
    "DownloadFigmaNode",
    "CreateFigmaComment",
    "SearchNotion",
    "ReadNotionPage",
    "ListNotionBlocks",
    "FindNotionRows",
    "CreateNotionPage",
    "AppendNotionPage",
    "EditNotionPage",
    "SearchGoogleMethods",
    "RunGoogleMethod",
    "SearchMicrosoftMethods",
    "RunMicrosoftMethod",
    "ListOneNoteNotebooks",
    "ListOneNoteSectionGroups",
    "ListOneNoteSections",
    "ListOneNotePages",
    "GetOneNotePage",
    "SearchOneNotePages",
    "GetOneNotePageHtml",
    "CreateOneNoteNotebook",
    "CreateOneNoteSection",
    "CreateOneNotePage",
    "AppendOneNotePage",
    "ListTeams",
    "ListTeamsChannels",
    "ListTeamsChats",
    "ReadTeamsMessages",
    "SendTeamsMessage",
    "ReplyTeamsChannelMessage",
    "ListInstantlyCampaigns",
    "ListInstantlyReplies",
    "SearchInstantlyMethods",
    "RunInstantlyMethod",
    "ListFinanceActions",
    "RunFinanceRead",
    "ReadFinance",
    "ReadPortfolio",
    "SearchAppActions",
    "RunAppAction",
    "ListHackerNewsStories",
    "ListMessagingEvents",
    "ReadYouTubeTranscript",
    "SearchXquik",
    "ReadXquikPost",
    "ListXquikUserPosts",
    "ReadXquikThread",
    "SearchX",
    "ReadXPost",
    "ListXUserPosts",
    "ReadXThread",
    "ReadFeed",
    "SearchReddit",
    "ReadRedditPost",
    "ListSubredditPosts",
    "SearchYouTube",
    "ReadYouTubeItem",
    "ListYouTubePlaylistVideos",
    "ListYouTubeComments",
    "ListLinkedInCompanyPosts",
    "ReadLinkedInCompany",
    "ReadLinkedInProfile",
    "ListTikTokComments",
    "ReadTikTokTranscript",
    "ReadTikTokVideo",
    "SearchTikTok",
    "ReadTikTokProfile",
    "ListTikTokVideos",
    "ListPolymarketEvents",
    "ReadPolymarketItem",
    "ReadPolymarketOrderBook",
    "SearchHackerNews",
    "ReadHackerNewsItem",
    *WEB_TOOLS,
    "SearchObsidian",
    "ReadObsidianNote",
    "CreateObsidianNote",
    "AppendObsidianNote",
    "EditObsidianNote",
    "MacReadNotes",
    "MacWriteNotes",
    "SearchIMessages",
    "ReadIMessageConversation",
    "OpenIMessageAttachment",
    "ListIMessageConversations",
    "ReadIMessageActivity",
    "SendIMessage",
    "FindMacContacts",
    "SearchMacMail",
    "ReadMacMail",
    "DraftMacMail",
    "SearchComputerFiles",
    "ListComputerFolder",
    "RunComputerCommand",
    "CheckComputerCommand",
    "StopComputerCommand",
    "ListMachines",
    "OpenUrl",
    "ReadPageElements",
    "ReadPageText",
    "SearchPage",
    "FindPageElements",
    "ListElementOptions",
    "AnswerPageDialog",
    "ClickElement",
    "DragElement",
    "LocatePageTarget",
    "ClickPoint",
    "DragPoint",
    "FetchPageFile",
    "ProposeElementClick",
    "TypeIntoElement",
    "SelectOption",
    "FillBrowserForm",
    "RunBrowserCode",
    "PressKey",
    "ScrollPage",
    "GoBack",
    "MoveInHistory",
    "WaitForPage",
    "ListDownloads",
    "ReadPageDiagnostics",
    "ListPageRegions",
    "ReadPageRegion",
    "ManageBrowserTabs",
    "AttachFileToElement",
    "LookAtPage",
    BROWSER_ASK_USER,
    REQUEST_USER_FORM,
    "RemapSecureFormFields",
    "OpenCloudComputerApp",
    "BoxStatus",
    "Computer",
    "Screenshot",
    "SavePageAsPdf",
    "RecordScreen",
    "CaptureComputerAudio",
    "PublishScreenRecording",
    "Shell",
    "AwaitShell",
    "Read",
    "SearchFiles",
    "WriteFile",
    "EditFile",
    "DeleteFile",
    "PublishFile",
    "GetUserVoice",
    "ReadUiMap",
    "SearchAtlasDocs",
    "ListGitHubRepositories",
    "CloneGitHubRepository",
    "PublishGitHubBranch",
    "CheckGitHubWrite",
)

# A run nobody watches leaves a login card instead
# (docs/specs/2026-10-29-cloud-computer.md, Routines and logins).
_SECURE_FORM = (REQUEST_USER_FORM, "RemapSecureFormFields")

_PROSPECT_READS = ("ReadProspectList",)
_INSTANTLY_API = ("SearchInstantlyMethods", "RunInstantlyMethod")
_READS_CAMPAIGNS = (
    *(name for name in _CHAT if name not in _INSTANTLY_API),
    *_PROSPECT_READS,
    "ListenToAudio",
    "ReadMessageFile",
)
_READS_WITHOUT_FORM = tuple(name for name in _READS_CAMPAIGNS if name not in _SECURE_FORM)
_CHECKOUTS = frozenset({"CloneGitHubRepository", "PublishGitHubBranch", "CheckGitHubWrite"})
_UNASKED_READS = tuple(name for name in _READS_WITHOUT_FORM if name not in _CHECKOUTS)
_DELEGATES = frozenset({"Task", "CheckSubagent", "MessageSubagent", "StopSubagent"})
_ON_THE_CLOUD_COMPUTER = frozenset(
    {
        "BoxStatus",
        "Shell",
        "AwaitShell",
        "WriteFile",
        "EditFile",
        "DeleteFile",
        "SearchFiles",
        "RunSkillHelper",
        "CloneGitHubRepository",
        "PublishGitHubBranch",
        "CheckGitHubWrite",
    }
)
# At the user's word
# (docs/adr/2026-10-12-files-reach-the-whole-mac-at-the-reps-request.md).
_MAC_FILE_CHANGES = (
    "OpenComputerFile",
    "EditComputerFiles",
    "CopyFromCloudComputer",
    "CopyToCloudComputer",
)

# A chat's userComputerUse Subagent and a live Compose press on its own device.
# (docs/adr/2026-10-30-atlas-drives-apps-on-the-users-computer-through-the-helper.md).
USERS_APPS = "mac_apps"
USERS_SCREEN_CONTROL = "mac_screen_control"
_DRIVES_THE_USERS_SCREEN = (
    "LookAtComputerScreen",
    "ClickComputerScreen",
    "DragComputerScreen",
    "MoveComputerScreen",
    "ScrollComputerScreen",
    "PressKeyOnComputerScreen",
    "TypeOnComputerScreen",
)
DRIVES_THE_USERS_SCREEN = frozenset(_DRIVES_THE_USERS_SCREEN)
_DRIVES_THE_USERS_COMPUTER = (
    "ListComputerApps",
    "FindComputerApp",
    "CheckComputerAppPermissions",
    "ReadComputerAppState",
    "LookAtComputerApp",
    "ClickInComputerApp",
    "DragInComputerApp",
    "HoverInComputerApp",
    "ScrollInComputerApp",
    "PressKeyInComputerApp",
    "TypeInComputerApp",
    "SetComputerAppValue",
    "PerformComputerAppAction",
    "FocusComputerApp",
    "WaitForComputerApp",
    *_DRIVES_THE_USERS_SCREEN,
)
DRIVES_THE_USERS_COMPUTER = frozenset(_DRIVES_THE_USERS_COMPUTER)

_TOOLSETS: dict[str, tuple[str, ...]] = {
    # A chat asks with a SendToUser widget, never AskUserQuestion
    # (docs/adr/2026-11-02-a-question-goes-last-and-ends-the-turn.md).
    "chat": (
        *TALKS_IN_CHAT,
        *(name for name in _CHAT if name != ASK_USER_QUESTION),
        *ROLODEX_CHANGES,
        "SaveEmailDraft",
        "UpdateStandingChecks",
        "UpdateLessons",
        WRITING_FIRST,
        "AskToConnect",
        "ListenToAudio",
        "ReadMessageFile",
        "DownloadFile",
        SHOW_INFO_CARDS,
        *_MAC_FILE_CHANGES,
        "UploadFile",
        "EditCrmRecord",
        "GenerateBrief",
        "ReadBrief",
        "UpdateBriefNotes",
        "UpdateRoutine",
        "ManagePlaybook",
        "ReadRoutineSource",
        "FindApolloProspects",
        "SaveAppProspects",
        *_PROSPECT_READS,
        "EditProspectList",
        "FindApolloEmails",
        "RunClayResearch",
        "SaveVaultEntry",
        "EditVaultEntry",
        "DeleteVaultEntry",
        "RequestSecret",
        # Never filled unattended
        # (docs/adr/2026-10-29-sign-ins-are-saved-once-for-every-task.md).
        "FillVaultLogin",
        "FillSentValue",
        "EnterSignInCode",
        "UsePasswordManager",
        "GetOnePasswordStatus",
        "RequestOnePasswordLogins",
        "FillOnePasswordLogin",
        "CreateInstantlyCampaign",
        "LaunchInstantlyCampaign",
        "ProposeFinanceChange",
        "RequestCardPurchase",
        RULE_PROPOSE,
        CODING_AGENT,
        READS_CODING_TOOL_SETUP,
        "CreateTeammate",
        "UpdateTeammateProfile",
        "SendToTeammate",
        "AtlasCode",
        "TeammateOutcome",
    ),
    # Compose hands no work to a Subagent
    # (docs/adr/2026-10-30-atlas-coordinates-and-delegates-past-two-rounds.md,
    # docs/adr/2026-11-04-compose-works-without-the-cloud-computer.md).
    "compose": (
        *_DRIVES_THE_USERS_COMPUTER,
        *(
            name
            for name in _READS_WITHOUT_FORM
            if name not in _DELEGATES and name not in _ON_THE_CLOUD_COMPUTER
        ),
        *ROLODEX_CHANGES,
        "UpdateRoutine",
        "ManagePlaybook",
        "UpdateStandingChecks",
        "UpdateLessons",
        RULE_PROPOSE,
    ),
    # Its CRM edits go straight through
    # (docs/adr/2026-10-15-atlas-edits-crm-records-without-a-card.md), and it manages routines
    # with `UpdateRoutine` (docs/adr/2026-10-29-routines-save-without-a-yes.md).
    "proactive": (
        *_UNASKED_READS,
        LEAVE_LOGIN_CARD,
        "UpdateRoutine",
        "UpdateRoutineProgress",
        "EditCrmRecord",
        "ProposeFinanceChange",
        "PublishResultCard",
        REPORT_ENVIRONMENT_PROBLEM,
    ),
    "child": (*_UNASKED_READS, "UpdateRoutine", *_DRIVES_THE_USERS_COMPUTER),
}
_TOOLSETS["direct_chat"] = (
    ASK_USER_QUESTION,
    *(name for name in _TOOLSETS["chat"] if name not in DIRECT_CHAT_EXCLUDED),
)
# It adds its run controls (docs/adr/2026-10-29-routine-runs-get-chats-tools.md).
NEEDS_THE_USER_THERE = frozenset(
    {
        *TALKS_IN_CHAT,
        ASK_USER_QUESTION,
        "AskToConnect",
        BROWSER_ASK_USER,
        "RequestSecret",
        "SaveEmailDraft",
    }
)
# A run nobody watches leaves a login card
# (docs/adr/2026-10-29-a-run-nobody-watches-leaves-a-login-card.md).
USERS_SIGN_INS = frozenset(
    {
        *_SECURE_FORM,
        "ListVaultEntries",
        "FillVaultLogin",
        "FillSentValue",
        "EnterSignInCode",
        "UsePasswordManager",
        "GetOnePasswordStatus",
        "RequestOnePasswordLogins",
        "FillOnePasswordLogin",
        "SaveVaultEntry",
        "EditVaultEntry",
        "DeleteVaultEntry",
    }
)
_TOOLSETS["routine"] = (
    *(
        name
        for name in _TOOLSETS["chat"]
        if name
        not in NEEDS_THE_USER_THERE
        | USERS_SIGN_INS
        | {
            "ReadRoutineSource",
            RULE_PROPOSE,
            SHOW_INFO_CARDS,
            "UpdateStandingChecks",
            "UpdateLessons",
            "UpdateReference",
            WRITING_FIRST,
            *ROLODEX_CHANGES,
            READS_CODING_TOOL_SETUP,
            "CreateTeammate",
            "UpdateTeammateProfile",
            "SendToTeammate",
        }
    ),
    "UpdateRoutineProgress",
    "PublishResultCard",
    LEAVE_LOGIN_CARD,
    REPORT_ENVIRONMENT_PROBLEM,
)
# Read-only preview toolset for routine dry runs: no sends, drafts, writes, or state mutations.
_TOOLSETS["routine_dry_run"] = (
    "RecallMemory",
    "ReadReferences",
    "SearchPastChats",
    "ReadTranscript",
    "ReadTrail",
    "SearchGlances",
    "ReadGlance",
    "SearchPublishedFiles",
    "ReadRetainedSource",
    *ROLODEX_READS,
    "SearchEmailThreads",
    "ReadEmailThread",
    "ListCalendarEvents",
    "FindFreeTime",
    "SearchConnectedFiles",
    "ReadConnectedFile",
    "FindContacts",
    "SearchSlack",
    "ReadSlackConversation",
    "FindSlackPeopleAndChannels",
    "ReadLinearIssue",
    "SearchLinear",
    "ReadLinearProject",
    "ListLinearComments",
    "SearchNotion",
    "ReadNotionPage",
    "ListNotionBlocks",
    "FindNotionRows",
    "ListGitHubRepositories",
    *WEB_TOOLS,
    "Read",
    "SearchFiles",
    "GetConnectorStatus",
)
# Atlas's own reaction to a change isn't offered the public LinkedIn reads
# (docs/adr/2026-10-11-public-linkedin-routines-select-exact-api-targets.md).
_TOOLSETS["wake_up"] = tuple(
    name for name in _TOOLSETS["proactive"] if name not in research_tools("linkedin")
)
# The round isn't offered them (docs/adr/2026-11-18-the-round-never-reads-money-apps.md).
MONEY_TOOLS = frozenset(
    {
        "ListFinanceActions",
        "RunFinanceRead",
        "ReadFinance",
        "ReadPortfolio",
        "ProposeFinanceChange",
        "RequestCardPurchase",
    }
)
ROUND_NEVER_HAS = frozenset(
    {
        ASK_USER_QUESTION,
        BROWSER_ASK_USER,
        *_SECURE_FORM,
        "PublishResultCard",
        "UpdateRoutineProgress",
        LEAVE_LOGIN_CARD,
        *MONEY_TOOLS,
    }
)
_TOOLSETS["round"] = (
    *(name for name in _TOOLSETS["wake_up"] if name not in ROUND_NEVER_HAS),
    "WriteRoundNote",
    "UpdateStandingChecks",
    "StartWakeUp",
)


_TOOLSETS["connection_assessment"] = _TOOLSETS["wake_up"]


_TOOLSETS["first_discovery"] = (
    *(
        name
        for name in _TOOLSETS["wake_up"]
        if name not in {"PublishResultCard", "UpdateRoutine", "UpdateRoutineProgress"}
    ),
    "PublishFirstDiscovery",
)
_TOOLSETS["wake_up"] = (*_TOOLSETS["wake_up"], CODING_AGENT)
_TOOLSETS["discussion"] = (
    *(
        name
        for name in _TOOLSETS["proactive"]
        if name not in {"UpdateRoutineProgress", LEAVE_LOGIN_CARD, REPORT_ENVIRONMENT_PROBLEM}
    ),
    *_SECURE_FORM,
    *ROLODEX_CHANGES,
    "SaveEmailDraft",
    "UpdateBriefNotes",
    WRITING_FIRST,
)
_TOOLSETS["brief_discussion"] = _TOOLSETS["discussion"]
# Read-only toolset for bounded proactiveResearcher helpers: no subagents, no screen-driving,
# no user-asking tools, no mutating tools.
_TOOLSETS["proactive_researcher"] = _TOOLSETS["routine_dry_run"]
# Proactive checks and wake-ups may dispatch up to 3 bounded read-only proactiveResearcher helpers.
_PROACTIVE_DELEGATION = ("Task", "CheckSubagent", "StopSubagent")
_TOOLSETS["proactive"] = tuple(dict.fromkeys((*_TOOLSETS["proactive"], *_PROACTIVE_DELEGATION)))
_TOOLSETS["wake_up"] = tuple(dict.fromkeys((*_TOOLSETS["wake_up"], *_PROACTIVE_DELEGATION)))


# A built-in brief gets a routine's tools
# (docs/adr/2026-11-04-built-in-briefs-get-a-routines-tools.md).
_TOOLSETS["brief"] = (
    *(
        name
        for name in _TOOLSETS["routine"]
        if name not in {"PublishResultCard", "UpdateRoutineProgress", CODING_AGENT}
    ),
    "SetBriefCategory",
)

# A login card's sign-in fills the saved login first
# (docs/adr/2026-11-15-a-login-cards-sign-in-fills-the-saved-login-first.md).
SIGNING_IN = (
    "ListVaultEntries",
    "FillVaultLogin",
    "OpenUrl",
    "ReadPageElements",
    "ReadPageText",
    "SearchPage",
    "FindPageElements",
    "ListElementOptions",
    "AnswerPageDialog",
    "ClickElement",
    "LocatePageTarget",
    "ClickPoint",
    "DragPoint",
    "TypeIntoElement",
    "SelectOption",
    "PressKey",
    "ScrollPage",
    "GoBack",
    "WaitForPage",
    "ManageBrowserTabs",
    BROWSER_ASK_USER,
    *_SECURE_FORM,
    REPORT_SIGNED_IN,
)
_TOOLSETS["sign_in"] = SIGNING_IN


def tools_in(toolset: str) -> tuple[str, ...]:
    """The tool names a toolset offers. Raises ValueError for a toolset that doesn't exist."""
    try:
        return TOOLSETS[toolset]
    except KeyError:
        raise ValueError(f"No toolset named {toolset!r}.") from None


_TOOLSETS["rolodex_reading"] = ROLODEX_READING
_TOOLSETS["rolodex_check"] = ROLODEX_CHECK

_TOOLSETS["tidy_up"] = (
    "UpdateOpenItems",
    "StartWakeUp",
    "SearchEmailThreads",
    "ReadEmailThread",
    "ListCalendarEvents",
    "SearchSlack",
    "ReadSlackConversation",
    "SearchLinear",
    "ReadLinearProject",
    "ListLinearComments",
    "ReadLinearIssue",
    "SearchConnectedFiles",
    "ReadConnectedFile",
    "FindContacts",
    "SearchAppActions",
    "RunAppAction",
    "ListGitHubRepositories",
    "SearchNotion",
    "ReadNotionPage",
    *WEB_TOOLS,
    REPORT_ENVIRONMENT_PROBLEM,
)

_TOOLSETS["financial"] = (
    "SubmitFinancialFindings",
    REPORT_ENVIRONMENT_PROBLEM,
    "Read",
    "SearchFiles",
    "SearchFinancialFindings",
    "SearchEmailThreads",
    "ReadEmailThread",
    "ListCalendarEvents",
    "SearchConnectedFiles",
    "ReadConnectedFile",
    "FindContacts",
    "SearchSlack",
    "ReadSlackConversation",
    "SearchLinear",
    "ReadLinearProject",
    "ListLinearComments",
    "ReadLinearIssue",
    "SearchNotion",
    "ReadNotionPage",
    "ListNotionBlocks",
    "FindNotionRows",
    "ListFinanceActions",
    "RunFinanceRead",
    "ReadFinance",
    "ReadPortfolio",
    *WEB_TOOLS,
    "ReadLinkedInProfile",
    "ReadLinkedInCompany",
    "SearchPastChats",
    "ReadTranscript",
    *ROLODEX_READS,
    "MacReadNotes",
    "SearchObsidian",
    "ReadObsidianNote",
)


# The Coordinator changes nothing else
# (docs/adr/2026-10-31-background-work-reports-to-a-coordinator.md).
_TOOLSETS["coordinator"] = (
    "ShowReport",
    "MarkReportStuck",
    "RewriteReportRoutine",
    "DropReport",
    "SearchRolodex",
    "ReadRolodexFile",
    CODING_AGENT,
)

_TOOLSETS["code"] = _CODE


TOOLSETS: MutableMapping[str, tuple[str, ...]] = OfferedToolsets(_TOOLSETS)
