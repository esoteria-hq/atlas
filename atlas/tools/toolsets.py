"""Named toolsets: concrete capabilities each kind of run may use before discovery assembly."""

from collections.abc import MutableMapping

from atlas.tools.offered_toolsets import LOOKS_AT_THE_SCREEN as LOOKS_AT_THE_SCREEN
from atlas.tools.offered_toolsets import OfferedToolsets
from atlas.tools.offered_toolsets import drives_the_screen as drives_the_screen
from atlas.tools.offered_toolsets import never_asks as never_asks
from atlas.tools.offered_toolsets import waits_on_the_user as waits_on_the_user
from atlas.tools.research_and_lookups import PARTNER_DATA, PROSPECT_FINDS, research_tools

# The tools that ask the rep a question and hand them the cloud computer, named once here so
# their rename is one line each.
ASK_USER_QUESTION = "AskUserQuestion"
BROWSER_ASK_USER = "RequestTakeOver"
REQUEST_USER_FORM = "RequestUserForm"
# What a run with nobody watching does at a sign-in it can't pass: it leaves a login card and goes
# on (`store.login_cards`).
LEAVE_LOGIN_CARD = "LeaveLoginCard"
# What a login card's own sign-in work says once the site shows the user signed in.
REPORT_SIGNED_IN = "ReportSignedIn"
# What Atlas found, as cards under its reply (`info_cards.py`): only a chat has a reply to show
# them under.
SHOW_INFO_CARDS = "ShowInfoCards"
# Offering a change to the user's Auto Review rules on a card: only chat and Compose, the runs of
# the user's own words, since a rule comes from nothing else (no routine, event or Subagent).
RULE_PROPOSE = "ProposeRuleChange"
# The user's word on when and how often Atlas writes to them first: only their chat and their
# discussion of a card, where a complaint about Atlas's notifications is said.
WRITING_FIRST = "SetWritingFirst"
# Atlas's one way to say anything to the user in their chat: everything else it writes there is
# private (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
SEND_TO_USER = "SendToUser"
# A SendToUser result's field: what is left of each file it sent whose checks didn't pass, which
# the harness reminds the run to tell the user (`undelivered_reply.UNFINISHED_UNSAID`).
SENT_UNFINISHED = "unfinished"
# The Status line beside the orb while Atlas works in a chat, in its own words.
SET_STATUS = "SetStatus"
# Grok Bot's tapback: one emoji on one of the user's messages (`store.reactions`).
REACT_TO_MESSAGE = "ReactToMessage"
# What a chat's run talks to the user with: its messages, its reactions and its Status line.
TALKS_IN_CHAT = (SEND_TO_USER, REACT_TO_MESSAGE, SET_STATUS)
# The tools that start and steer Subagents.
SUBAGENT_TOOLS = frozenset({"Task", "CheckSubagent", "MessageSubagent", "StopSubagent"})
# Reading the user's Claude Code or Codex setup on their Mac, behind its card: only when the user
# asks in their chat, never in work nobody asked for (Grok Bot's FetchConnectedActivity: "Never
# call proactively"; docs/adr/2026-11-12-atlas-reads-the-users-coding-tool-setup-after-its-card.md).
READS_CODING_TOOL_SETUP = "FetchConnectedActivity"
# Handing repository work to a coding job: the main agent's alone (chat, a routine's run, a
# Wake-up, the Coordinator), never a Subagent's, as Grok Bot's prompt keeps its CloudAgent
# (docs/adr/2026-11-07-atlas-hands-repository-work-to-coding-agents.md).
CODING_AGENT = "CodingAgent"
# Grok Bot's dynamic tools, which look up and call every tool a run doesn't define
# (`atlas.tools.discovery`).
GET_DYNAMIC_TOOLS = "GetDynamicTools"
CALL_DYNAMIC_TOOL = "CallDynamicTool"

# Reading the Rolodex's pages, and the whole of keeping them (.scratch/rolodex-wiki/spec.md).
ROLODEX_READS = (
    "ReadRolodexIndex",
    "SearchRolodex",
    "ReadRolodexFile",
    "ListRolodexLinks",
    "FindRolodexRoutes",
)
# Changing the pages: only in runs the user's own words started (their chat, Compose and their
# discussion of a card or brief) and in a Rolodex reading. Every other run leaves a Rolodex note
# (`ROLODEX_NOTE`) for the next reading to check
# (docs/adr/2026-10-30-only-the-users-own-runs-and-the-reading-write-rolodex-pages.md).
# `UpdateRolodex` forgets only in chat (`tools.rolodex_pages`).
ROLODEX_CHANGES = ("UpdateRolodex", "ListRolodexHistory")
ROLODEX_PAGES = (*ROLODEX_READS, *ROLODEX_CHANGES)
ROLODEX_NOTE = "LeaveRolodexNote"
# A Rolodex reading: every source it reads (atlas.rolodex_sources) and Glances, only to read, the
# pages it keeps, and what it hands the memory upkeep from the user's own mail and Slack. Its app
# tools reach only a CRM. Never the user's chats with Atlas, which are the memory upkeep's to read:
# each source is read by one job (docs/adr/2026-10-31-each-source-is-read-by-one-job.md), but for
# Glances, which both hourly jobs read, each for its own side
# (docs/adr/2026-11-05-both-hourly-jobs-read-glances.md).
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
    "ListChangedMacDocuments",
    "ListMachines",
    "Read",
    "SearchMacFiles",
    "ListMacFolder",
    "ReadRolodexUpload",
    "SearchGlances",
    "ReadGlance",
    *ROLODEX_PAGES,
    "SettleRolodexNote",
    "SubmitUserFact",
)
# A reading's check (`api.rolodex_checks`): the pages and source notes, the mail and meetings a
# note names, only to read, and UpdateRolodex to correct the reading's pages and log the check
# (`tools.rolodex_pages` refuses it an undo, a forget or a delete).
ROLODEX_CHECK = ("ReadEmailThread", "ListCalendarEvents", *ROLODEX_READS, "UpdateRolodex")
# What only the user's own conversation (`run_kind.RunKind.own_conversation`) does: save or reset
# a skill. Work the user didn't start in chat (a wake-up, a routine, a brief, Compose, a helper)
# reads other people's words, which must never rewrite how Atlas works, so no other kind is
# offered it (`offered_toolsets.OfferedToolsets`). A question another run asked keeps that run's
# toolset when the user answers it in chat, so it stays that run's.
SAVES_SKILLS = frozenset({"UpdateSkill"})


_CHAT = (
    "WriteCanvas",
    "EditCanvas",
    "ReadCanvas",
    "ListCanvases",
    "SetCanvasData",
    "SaveCanvasImage",
    "WriteDoc",
    "ReadDoc",
    "ListDocs",
    "GenerateImage",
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
    "SearchPastChats",
    "ReadTranscript",
    # What Atlas did, read from its own records (`trail_read`).
    "ReadTrail",
    # What the user looked at on their Mac, kept on their server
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
    "SaveEmailDraft",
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
    "ListInstantlyCampaigns",
    "ListInstantlyReplies",
    "SearchInstantlyMethods",
    "RunInstantlyMethod",
    "ListFinanceActions",
    "RunFinanceRead",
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
    "WebSearch",
    "WebFetch",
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
    "SearchMacFiles",
    "ListMacFolder",
    "RunMacCommand",
    "CheckMacCommand",
    "StopMacCommand",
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
    # The Secure Form: in a chat under the reply; from Atlas's own work, a card on Approvals.
    REQUEST_USER_FORM,
    "RemapSecureFormFields",
    "OpenCloudComputerApp",
    "Computer",
    "Screenshot",
    "SavePageAsPdf",
    "RecordScreen",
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
    "ListGitHubRepositories",
    "CloneGitHubRepository",
    "PublishGitHubBranch",
    "CheckGitHubWrite",
)

# Asking the user for private values a page needs: where the user is (their chat, their discussion
# of a card) and a login card's own sign-in work, whose form is on that card. A routine's, Atlas's
# own or an event's run leaves a login card instead (.scratch/cloud-computer-grok/spec.md, Routines
# and logins); Compose and Subagents hand a sign-in over.
_SECURE_FORM = (REQUEST_USER_FORM, "RemapSecureFormFields")

# Prospect lists: finding people, keeping or dropping rows, getting their emails and researching
# their companies (on cost cards, or with Atlas's own lookups on a Sales quote), putting them into
# an Instantly campaign and launching it (on a card) change them or act on them, which only chat
# and a saved routine's run do; Compose reads them.
_PROSPECT_READS = ("ReadProspectList",)
# Instantly's general call can change campaigns, which only chat and routines do, and its method
# search finds only what that call runs; Compose gets Instantly's reads (ListInstantlyCampaigns,
# ListInstantlyReplies).
_INSTANTLY_API = ("SearchInstantlyMethods", "RunInstantlyMethod")
_READS_CAMPAIGNS = (
    *(name for name in _CHAT if name not in _INSTANTLY_API),
    *_PROSPECT_READS,
    "ReadMessageFile",
)
# What Compose, Atlas's own work and a Subagent start from: chat's reads, without the Secure Form.
_READS_WITHOUT_FORM = tuple(name for name in _READS_CAMPAIGNS if name not in _SECURE_FORM)
# Checking a Repository out and pushing it, which Atlas does only when the user explicitly asks
# (Grok Bot's clone exception, ~/code/atlas-studies/grokbot/skills/managed/code-changes/SKILL.md,
# lines 4-7): never in work nobody asked for or a Subagent's, where code goes to a coding job.
_CHECKOUTS = frozenset({"CloneGitHubRepository", "PublishGitHubBranch", "CheckGitHubWrite"})
_UNASKED_READS = tuple(name for name in _READS_WITHOUT_FORM if name not in _CHECKOUTS)
# Handing work to a Subagent and following it.
_DELEGATES = frozenset({"Task", "CheckSubagent", "MessageSubagent", "StopSubagent"})
# Work on the cloud computer itself: its shell, its files, a skill's helper and a checked-out repo.
# Read stays with Compose, which reads a file on the user's Mac with it (machineId).
_ON_THE_CLOUD_COMPUTER = frozenset(
    {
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
# Atlas's own lookups on a Sales quote the rep paid for in chat: a Subagent of that task shares the
# quote's hold (each lookup gated by `sales_quotes.covering`, which covers the task family), so it
# may look up within it; Compose never pays for Atlas's work, and a routine's run pays only through
# its quote card.
_ATLAS_LOOKUPS = (*PROSPECT_FINDS, *PARTNER_DATA)
# Opening and changing files on the user's Mac happen at the user's word, in chat or a routine they
# set up; Compose and the runs it starts only read them
# (docs/adr/2026-10-12-files-reach-the-whole-mac-at-the-reps-request.md).
_MAC_FILE_CHANGES = (
    "OpenMacFile",
    "EditMacFiles",
    "CopyFromCloudComputer",
    "CopyToCloudComputer",
)

# Driving one app on the user's own computer through Atlas there (the connector Apps, `mac_apps`):
# a chat's userComputerUse Subagent's alone, as Grok Bot withholds its `computer_*` tools from its
# main agent (docs/adr/2026-10-30-atlas-drives-apps-on-the-users-computer-through-the-helper.md).
USERS_APPS = "mac_apps"
_DRIVES_THE_USERS_COMPUTER = (
    "ListMacApps",
    "FindMacApp",
    "CheckMacAppPermissions",
    "ReadMacAppState",
    "LookAtMacApp",
    "ClickInMacApp",
    "DragInMacApp",
    "HoverInMacApp",
    "ScrollInMacApp",
    "PressKeyInMacApp",
    "TypeInMacApp",
    "SetMacAppValue",
    "PerformMacAppAction",
    "WaitForMacApp",
)
DRIVES_THE_USERS_COMPUTER = frozenset(_DRIVES_THE_USERS_COMPUTER)

# Each toolset as listed here; a run is offered it less the tools that drive the screen, which the
# tools declare as they register (`TOOLSETS`).
_TOOLSETS: dict[str, tuple[str, ...]] = {
    # A Connect card is the rep's chat's own: anywhere else the same need is a stuck card.
    # A chat asks with a SendToUser widget, never AskUserQuestion
    # (docs/adr/2026-11-02-a-question-goes-last-and-ends-the-turn.md).
    "chat": (
        *TALKS_IN_CHAT,
        *(name for name in _CHAT if name != ASK_USER_QUESTION),
        *ROLODEX_CHANGES,
        # HEARTBEAT.md: the user's standing checks, added at their word, as Compose and the round
        # keep them too (.scratch/proactivity/issues/16).
        "UpdateStandingChecks",
        # LESSONS.md: what Atlas noticed, read, removed or corrected at the user's word
        # (`tools.update_lessons`).
        "UpdateLessons",
        # When and how often Atlas writes to the user first, at their word (`tools.writing_first`).
        WRITING_FIRST,
        "AskToConnect",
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
        "ReadRoutineSource",
        "FindApolloProspects",
        "SaveAppProspects",
        *_PROSPECT_READS,
        "EditProspectList",
        "FindApolloEmails",
        "RunClayResearch",
        "ProposeSalesQuote",
        "ProposeMailboxRenewal",
        "SaveBusinessAddress",
        # The user's own details given in their chat (`tools.vault`); other runs only read them.
        "SaveVaultEntry",
        "EditVaultEntry",
        "DeleteVaultEntry",
        # A secret for the cloud computer's commands, asked with its card while the user is there
        # (`tools.secret_request`); no other run asks.
        "RequestSecret",
        # A saved login typed into a page while the user is there to see it: other runs never
        # fill a secret unattended (docs/adr/2026-10-29-sign-ins-are-saved-once-for-every-task.md).
        "FillVaultLogin",
        # And a password or code the user sent in this chat, typed privately on its site.
        "FillSentValue",
        # And a sign-in's emailed code, read from the user's inbox and typed into the page.
        "EnterSignInCode",
        # And the user's password manager filling a page, or being connected.
        "UsePasswordManager",
        *_ATLAS_LOOKUPS,
        "CreateInstantlyCampaign",
        "LaunchInstantlyCampaign",
        "ProposeFinanceChange",
        "RequestCardPurchase",
        RULE_PROPOSE,
        CODING_AGENT,
        READS_CODING_TOOL_SETUP,
    ),
    # A Compose press, a proactive run and a subagent do what chat does but change prospect
    # lists or Instantly (a subagent's Atlas lookups aside); a Compose press asks the rep back
    # when it can't tell what they mean, and offers a rule the user says, as chat does.
    # It does its own work in one quick press, so it hands none to a Subagent and does no heavy work
    # on the cloud computer: its answer goes into the app in front within the press
    # (docs/adr/2026-10-30-atlas-coordinates-and-delegates-past-two-rounds.md,
    # docs/adr/2026-11-04-compose-works-without-the-cloud-computer.md).
    "compose": (
        *(
            name
            for name in _READS_WITHOUT_FORM
            if name not in _DELEGATES and name not in _ON_THE_CLOUD_COMPUTER
        ),
        *ROLODEX_CHANGES,
        "UpdateRoutine",
        "UpdateStandingChecks",
        "UpdateLessons",
        RULE_PROPOSE,
    ),
    # A routine may propose a finance change too: its Finance card waits for the rep. Its CRM
    # edits go straight through, as chat's do
    # (docs/adr/2026-10-15-atlas-edits-crm-records-without-a-card.md). Every run of Atlas's own
    # manages routines, its own included, with `UpdateRoutine`
    # (docs/adr/2026-10-29-routines-save-without-a-yes.md).
    "proactive": (
        *_UNASKED_READS,
        LEAVE_LOGIN_CARD,
        "UpdateRoutine",
        "UpdateRoutineProgress",
        "EditCrmRecord",
        "ProposeFinanceChange",
        "PublishResultCard",
    ),
    "child": (*_UNASKED_READS, "UpdateRoutine", *_ATLAS_LOOKUPS, *_DRIVES_THE_USERS_COMPUTER),
}
# A saved routine's run does what chat does, so anything the user can ask once they can ask on a
# schedule; money and sends still wait on their cards. It leaves out what needs the user there at
# that moment (it goes on with its best guess or is stuck), `ProposeRuleChange`, which requires the
# user's own conversation, and `ReadRoutineSource`, which also needs the user there: it turns
# finished work in the user's own conversation into a routine when they
# say "repeat this", asking them which task when unclear, and is refused outside that
# conversation (`api.routine_chat`). It changes no Rolodex page (`ROLODEX_CHANGES`): what it
# learns about people is a Rolodex note. It shows no info cards (`SHOW_INFO_CARDS`): its result
# card is where it reports, with no reply to show them under. It adds its run controls
# (docs/adr/2026-10-29-routine-runs-get-chats-tools.md).
NEEDS_THE_USER_THERE = frozenset(
    {*TALKS_IN_CHAT, ASK_USER_QUESTION, "AskToConnect", BROWSER_ASK_USER, "RequestSecret"}
)
# The user's sign-ins and their own details, which a routine's run never uses or changes: it never
# fills a secret with nobody there and leaves a login card instead
# (docs/adr/2026-10-29-a-run-nobody-watches-leaves-a-login-card.md). Nor does a Subagent read the
# Vault: Grok Bot gives none of its helpers or routine runs its vault tools ("Logins and payments
# need the user's approval in chat, which only the parent can ask for"; issue 71).
USERS_SIGN_INS = frozenset(
    {
        *_SECURE_FORM,
        "ListVaultEntries",
        "FillVaultLogin",
        "FillSentValue",
        "EnterSignInCode",
        "UsePasswordManager",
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
        # A standing check is added at the user's word in their chat, never by a routine's run.
        | {
            "ReadRoutineSource",
            RULE_PROPOSE,
            SHOW_INFO_CARDS,
            "UpdateStandingChecks",
            "UpdateLessons",
            WRITING_FIRST,
            *ROLODEX_CHANGES,
            # The user's coding tool setup is read only at their word in chat.
            READS_CODING_TOOL_SETUP,
        }
    ),
    "UpdateRoutineProgress",
    "PublishResultCard",
    LEAVE_LOGIN_CARD,
)
# A wake-up of Atlas's own: proactive work less the public LinkedIn reads, which Atlas's own
# reaction to a change isn't offered
# (docs/adr/2026-10-11-public-linkedin-routines-select-exact-api-targets.md).
_TOOLSETS["wake_up"] = tuple(
    name for name in _TOOLSETS["proactive"] if name not in research_tools("linkedin")
)
# The tools that work through the user's money apps (each declares `Account("finance")`), which the
# round isn't offered; the action decision refuses any such tool in the round's work by its
# declaration (`unasked_money`; docs/adr/2026-11-18-the-round-never-reads-money-apps.md).
MONEY_TOOLS = frozenset(
    {"ListFinanceActions", "RunFinanceRead", "ProposeFinanceChange", "RequestCardPurchase"}
)
# A round triages and brings no card: it never asks, carries on later or publishes a card; the
# Wake-ups it starts do. It reads no money app, so it isn't offered the money tools. It ends with
# its note for the next round.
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
    # Work an Open item needs now goes to a Wake-up of its own, the same an app's change starts.
    "StartWakeUp",
)


# A Connection assessment: a Wake-up that never asks, so it ends once it knows what needs the
# user; what blocks it stays an Open item for a later check.
_TOOLSETS["connection_assessment"] = _TOOLSETS["wake_up"]


_TOOLSETS["first_discovery"] = (
    *(
        name
        for name in _TOOLSETS["wake_up"]
        if name not in {"PublishResultCard", "UpdateRoutine", "UpdateRoutineProgress"}
    ),
    "PublishFirstDiscovery",
)
# A Wake-up may hand repository work to a coding job, judged by Auto Review as work nobody asked
# for; the runs made from its tools above (a Round, a connection assessment, the first discovery)
# triage or look, and start none.
_TOOLSETS["wake_up"] = (*_TOOLSETS["wake_up"], CODING_AGENT)
# The user's own discussion of a card: what Atlas's own work may do, without that work's run
# controls, and changing Rolodex pages, as the user's own words may; `UpdateRoutine` for an explicit
# request to run its routine again or change it. The user is there, so a sign-in is theirs to fill
# in a Secure Form, never a login card.
_TOOLSETS["discussion"] = (
    *(
        name
        for name in _TOOLSETS["proactive"]
        if name not in {"UpdateRoutineProgress", LEAVE_LOGIN_CARD}
    ),
    *_SECURE_FORM,
    *ROLODEX_CHANGES,
    "UpdateBriefNotes",
    WRITING_FIRST,
)
# The user's discussion of one of their briefs: a discussion, where a lasting change to how that
# kind of brief is made is saved as a note on it (or, rarely, as its personal version).
# It shares discussion's tools and differs only in what discovery loads up front.
_TOOLSETS["brief_discussion"] = _TOOLSETS["discussion"]


# A built-in brief's run has a saved routine's tools, as a morning brief the user saved as a routine
# would in Grok Bot: its skill says what to read, not which tools it gets. It ends with the brief,
# not a result card, so it leaves out a routine's run controls, and says its card's worth with
# `SetBriefCategory` (docs/adr/2026-11-04-built-in-briefs-get-a-routines-tools.md).
_TOOLSETS["brief"] = (
    *(
        name
        for name in _TOOLSETS["routine"]
        if name not in {"PublishResultCard", "UpdateRoutineProgress", CODING_AGENT}
    ),
    "SetBriefCategory",
)

# A login card's own sign-in work (`store.login_cards`): open the site's sign-in page, fill the
# login the Vault holds for it, else ask the user for it with the Secure Form on the card or hand
# them the Screen, then press the page's own sign-in button and check. The user's Continue started
# it, so a Vault fill goes ahead (`users_chat.user_is_there`), as Grok Bot's chat signs in with the
# saved login first when its routine wakes it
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

# The hourly tidy-up (`api.tidy_up`) reads the sources behind the cards on Home and changes
# nothing but Open items; RunAppAction refuses it any action that changes something. A card out
# of date goes to a Wake-up of its own, which redoes it (StartWakeUp, refused to the settle and
# the one-time cleanup that share these tools).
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
    "WebSearch",
    "WebFetch",
)

# Independent financial investigation permits reads and one internal, checked submission. Read
# and SearchFiles open only its saved results there: the rest of a source its first message cut
# (`financial_brief`) or of a long result (`file_tools`).
_TOOLSETS["financial"] = (
    "SubmitFinancialFindings",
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
    "WebSearch",
    "WebFetch",
    "ReadLinkedInProfile",
    "ReadLinkedInCompany",
    "SearchPastChats",
    "ReadTranscript",
    *ROLODEX_READS,
    "MacReadNotes",
    "SearchObsidian",
    "ReadObsidianNote",
)


# The Coordinator decides on the reports background work left it, and changes nothing else
# (docs/adr/2026-10-31-background-work-reports-to-a-coordinator.md) but repository work a report
# calls for, which it hands to a coding job as the main agent
# (docs/adr/2026-11-07-atlas-hands-repository-work-to-coding-agents.md).
_TOOLSETS["coordinator"] = (
    "ShowReport",
    "MarkReportStuck",
    "RewriteReportRoutine",
    "DropReport",
    # Who a report is about, past the Rolodex's index in its prompt.
    "SearchRolodex",
    "ReadRolodexFile",
    # And repository work a report calls for, handed to a coding job.
    CODING_AGENT,
)


TOOLSETS: MutableMapping[str, tuple[str, ...]] = OfferedToolsets(_TOOLSETS)
