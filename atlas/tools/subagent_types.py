"""Subagent types, named as Grok Bot names them, and each type's manifest: the tools it gets and,
for every tool it lacks, the reason (.scratch/grokbot-subagents/spec.md, from Grok Bot's
`tools-by-agent.md`). Every tool of the catalog is in exactly one group of every manifest."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from atlas.browser_state import on_the_screen
from atlas.browsing_place import has_browser
from atlas.config import has_cloud_computer, watches_videos
from atlas.store.run_kind import kind_of
from atlas.tools.toolsets import (
    ASK_USER_QUESTION,
    BROWSER_ASK_USER,
    CODING_AGENT,
    DRIVES_THE_USERS_COMPUTER,
    NEEDS_THE_USER_THERE,
    ROLODEX_READS,
    RULE_PROPOSE,
    SUBAGENT_TOOLS,
    TALKS_IN_CHAT,
    USERS_SIGN_INS,
    tools_in,
)

type SubagentType = Literal[
    "executor", "knowledgeWork", "computerUse", "userComputerUse", "watchVideo", "videoReview"
]
# The types Atlas's background work runs as, started for the Coordinator, never by a model's
# `Task` (docs/adr/2026-10-31-background-work-reports-to-a-coordinator.md).
type BackgroundType = Literal["routineRun", "openItemCheck", "brief", "financial"]
BACKGROUND_TYPES: tuple[BackgroundType, ...] = ("routineRun", "openItemCheck", "brief", "financial")
SUBAGENT_TYPES: tuple[SubagentType, ...] = (
    "executor",
    "knowledgeWork",
    "computerUse",
    "userComputerUse",
    "watchVideo",
    "videoReview",
)
# The types whose work is on the cloud computer's screen: a hand-off to one is Atlas on its
# computer, as Grok Bot's Status line says ("On its computer"), and the desktop's chat follows
# it (`scripts/gen_contracts.py` sends it as `SCREEN_STEPS.helpers`).
ON_THE_CLOUD_COMPUTER: frozenset[SubagentType] = frozenset({"computerUse"})


def _work_tools(cloud_computer: bool) -> str:
    """The work tools an executor or knowledgeWork has on this profile."""
    shell = "the cloud computer's shell and files, " if cloud_computer else ""
    return f"{shell}web search, the user's connected apps and Atlas's research sources"


def _executor(cloud_computer: bool, browser: bool) -> str:
    """Grok Bot's executor, saying only what it has on this profile, and where the work it lacks
    the tools for goes: browser work to computerUse wherever Atlas browses, desktop work too on a
    cloud computer."""
    browser_work = (
        ", and browser and desktop work to computerUse"
        if cloud_computer
        else ", and browser work to computerUse"
        if browser
        else ""
    )
    tools = _work_tools(cloud_computer)
    return (
        f"Your workhorse: a background Subagent with your work tools ({tools}) that carries "
        "one stream of work while you stay available to the user. Reuse or resume "
        "an idle executor for new work in the same workstream. Typically you'll use one or two "
        "active executors; four is a soft maximum unless the user is explicitly multitasking or "
        "asks for parallel threads. It starts with no context. The prompt must be "
        "self-contained: the goal, the specifics, relevant conversation context, any memories or "
        "user preferences that matter, explicit success criteria, and what to report back. Pass "
        "readonly: true when it must change nothing. It runs headless and cannot talk to the "
        "user; it reports its result back to you, and you deliver it. It has no browser, "
        "desktop, skill, document or Subagent tools, so decks, spreadsheets and documents go to "
        f"knowledgeWork{browser_work}."
    )


def _knowledge_work(cloud_computer: bool) -> str:
    """knowledgeWork, the one type with skills and the document tools, with what it has on this
    profile."""
    return (
        "A background Subagent for office deliverables: decks, spreadsheets, documents, Notion "
        "pages, emails, Slack messages and reports. It makes PowerPoint, Word, Excel, PDF, CSV and "
        "web page (.html) files, HTML decks included, and Canvases (a dashboard or report the "
        "user reads is a Canvas), as new drafts, "
        "edits or updates. Send document and deck work here, not to executor. It has your work "
        "tools "
        f"({_work_tools(cloud_computer)}), the document tools and skills of its own; it has no "
        "browser, desktop or Subagent tools. Use it for a new deliverable of these kinds or when "
        "a skill names it; it follows the skills for the deliverable it builds. Before you start "
        "one for a deck, spreadsheet or document, load that deliverable's skill (slides for a "
        "deck, xlsx, docx or pdf) and do first what it says needs the user, such as a deck's "
        "outline: the Subagent cannot ask them. The files it makes reach the user only when you "
        "attach them, by the ids its report gives. It starts with no context. The prompt must be "
        "self-contained: the goal, the source material, relevant conversation context, any "
        "memories or user preferences that matter, the audience, the tone, the destination, and "
        "what to report back."
    )


# The types the model may start, each with what the main agent is told it is for (Grok Bot's
# `Task` descriptions, .scratch/grokbot-subagents/spec.md), as a profile with a cloud computer
# reads them; `offered_in` says each as this profile has it.
OFFERED_TYPES: dict[SubagentType, str] = {
    "executor": _executor(cloud_computer=True, browser=True),
    "knowledgeWork": _knowledge_work(cloud_computer=True),
    "computerUse": (
        "Delegate a self-contained browser or desktop task to a background Subagent that "
        "operates this task's browser and screen on the cloud computer: websites, web apps, "
        "file dialogs and drags. It shares the browser's sign-ins, and when a site needs the "
        "user to sign in it hands them the screen and waits. Only one runs at a time. It cannot "
        "ask follow-ups, so give it a tightly scoped, self-contained task, the smallest concrete "
        "step rather than a sprawling goal, with the specifics it needs (site, account, exact "
        "values), the outcome and constraints rather than the clicks, a stop point and what to "
        "report; break a big goal into several narrow dispatches, and if one runs long or loops, "
        "steer it with MessageSubagent or stop it with StopSubagent. A captcha is not a human "
        "step: it attempts every one itself, whether a checkbox, a puzzle or an image challenge, "
        "and hands the screen over only after it tried and could not get past it. A "
        "press-and-hold I'm-human button is a mouse hold, not a human step: it holds it with "
        "ClickElement mode hold and hold_ms until the widget completes."
    ),
    "watchVideo": (
        "Describe or analyze videos with an expert video description and analysis model: use "
        "it for a video the user sent; for one you made, use videoReview. Pass the video in "
        "file_attachments: one the user sent in chat by its message_file_id, else its path. Always "
        "start by asking \u201cDescribe what is happening in the attached video, in detail\u201d; "
        "resume the same one, with the video attached again, for more specific follow-up "
        "questions. Include what the conversation "
        "says the video may contain and why it matters."
    ),
    "videoReview": (
        "Analyze a video you made (a demo you recorded) with an expert visual video model before "
        "you describe or show it: pass its path in file_attachments, and say (1) what you believe "
        "is in the video and (2) the questions to verify."
    ),
    "userComputerUse": (
        "Delegate a self-contained step in one app on the user's own computer to a background "
        "Subagent that drives that app through Atlas there, without taking the user's screen or "
        "cursor: Notes, Finder, Calendar, Mail, Keynote, any app with a Dock icon. Their "
        "computer is a second computer: computerUse and Screenshot cannot see it. Use it when the "
        "request points at the user's computer, such as their screen, anything they have open, "
        "apps installed there, or sound and video they should see or hear; the user hears sound "
        "only from their computer. When nothing points at their computer, use your cloud "
        "computer; websites go to computerUse. To send an email as the user from Mail, use "
        "DraftExternalMessage instead; its card is the user's approval. It works one app "
        "at a time and cannot ask follow-ups, so give it the app, the exact values, the outcome "
        "rather than the clicks, a stop point and what to report. It stops right before deleting "
        "data, changing accounts, permissions or settings, saving passwords or cards, installing "
        "software, messaging people, subscribing or paying, and reports Status: blocked with "
        "that step: ask the user in one plain question, and on their yes resume it with their "
        "approval of exactly that step. When it reports a permission their computer is missing "
        "(Accessibility or Screen Recording) or Apps switched off, tell them what to turn on. "
        "When it stops because a browser would come to the front, tell the user, then dispatch "
        "it again and say they know. Start it only on a turn the user began: on a wake no one "
        "asked for, tell the user what you need from their computer instead."
    ),
}
# The types that take a video, and the most an attachment of any type may be: one call carries
# them whole (Gemini's inline data).
VIDEO_TYPES = frozenset({"watchVideo", "videoReview"})
MOST_ATTACHED_BYTES = 20_000_000
# The arguments' key the tool hands delegation the attachments under, read and checked.
MEDIA = "_media"
# The types offered only in the user's own chat, where they are there to confirm what it does:
# never a routine, a round, a Wake-up or an Open item's check (.scratch/grokbot-subagents/spec.md).
ONLY_IN_CHAT: frozenset[SubagentType] = frozenset({"userComputerUse"})


def offered_in(toolset: str) -> dict[SubagentType, str]:
    """The types a run of `toolset` may start, with what each is for: those `ONLY_IN_CHAT` in the
    user's chat alone, the video types only once their model has its key, and computerUse only
    while the profile has a browser for it to drive (its cloud computer's, or Atlas's Chrome).
    The executor and knowledgeWork say only what they have on this profile."""
    videos, computer, browser = watches_videos(), has_cloud_computer(), has_browser()
    said: dict[SubagentType, str] = {
        **OFFERED_TYPES,
        "executor": _executor(computer, browser),
        "knowledgeWork": _knowledge_work(computer),
    }
    return {
        name: text
        for name, text in said.items()
        if (kind_of(toolset).users_chat or name not in ONLY_IN_CHAT)
        and (videos or name not in VIDEO_TYPES)
        and (browser or name != "computerUse")
    }


@dataclass(frozen=True)
class Withheld:
    """Tools a type lacks, and why."""

    reason: str
    tools: frozenset[str]


@dataclass(frozen=True)
class Manifest:
    gives: frozenset[str]
    withheld: tuple[Withheld, ...]

    def reason(self, tool: str) -> str | None:
        """Why the type lacks `tool`; None when it has it or it isn't in the catalog."""
        return next((each.reason for each in self.withheld if tool in each.tools), None)


# The catalog in groups by what the tools are for; a manifest gives or withholds whole groups.
# Handing the user the screen is talking to them: Grok Bot's computerUse "can't talk to the user
# or hand off the box" (docs/adr/2026-11-19-the-chat-hands-the-user-the-screen.md).
_TALKS_TO_THE_USER = frozenset(
    {
        *TALKS_IN_CHAT,
        ASK_USER_QUESTION,
        "AskToConnect",
        RULE_PROPOSE,
        "RequestSecret",
        BROWSER_ASK_USER,
    }
)
_RUN_CONTROLS = frozenset(
    {
        "PublishResultCard",
        "PublishFirstDiscovery",
        "WriteRoundNote",
        "StartWakeUp",
        "UpdateRoutineProgress",
        "ShowReport",
        "MarkReportStuck",
        "RewriteReportRoutine",
        "DropReport",
    }
)
_SENDS = frozenset(
    {
        "DraftExternalMessage",
        "SendEmail",
        "SendSlackMessage",
        "SendIMessage",
        "SendCampaignMessage",
        "LaunchCampaign",
        "LaunchInstantlyCampaign",
        "CreateInstantlyCampaign",
        "ShareFile",
    }
)
_CAMPAIGN_CHANGES = frozenset(
    {"UpdateCampaign", "EditInstantlyCampaignQueue", "SearchInstantlyMethods", "RunInstantlyMethod"}
)
_MONEY = frozenset(
    {
        "RequestCardPurchase",
        "ProposeFinanceChange",
        "ProposeSalesQuote",
        "ProposeMailboxRenewal",
        "SaveBusinessAddress",
        "FindApolloEmails",
        "RunClayResearch",
    }
)
_PROSPECT_CHANGES = frozenset({"FindApolloProspects", "SaveAppProspects", "EditProspectList"})
_KEEPS_ATLAS = frozenset(
    {
        "UpdateMemory",
        "SetConnectorInstructions",
        "UpdateRoutine",
        "ReadRoutineSource",
        "UpdateSkill",
        "UpdateOpenItems",
        "UpdateStandingChecks",
        "UpdateLessons",
        "UpdateRolodex",
        "GenerateBrief",
        "UpdateBriefNotes",
        "SetBriefCategory",
        "ReadBrief",
    }
)
_SKILLS = frozenset({"Skill", "RunSkillHelper"})
_PRIVATE_MESSAGES = frozenset(
    {
        "SearchIMessages",
        "ReadIMessageConversation",
        "OpenIMessageAttachment",
        "ListIMessageConversations",
        "ReadIMessageActivity",
        "SearchMacMail",
        "ReadMacMail",
        "MacReadNotes",
        "MacWriteNotes",
        "SearchObsidian",
        "ReadObsidianNote",
        "CreateObsidianNote",
        "AppendObsidianNote",
        "EditObsidianNote",
        "ListChangedMacDocuments",
    }
)
# Not CopyToCloudComputer, which changes nothing there and copies a chat's or Atlas's file too.
_USER_COMPUTER_CHANGES = frozenset(
    {
        "OpenMacFile",
        "EditMacFiles",
        "CopyFromCloudComputer",
        "RunMacCommand",
        "CheckMacCommand",
        "StopMacCommand",
        "DraftMacMail",
    }
)
# Canvases stay knowledgeWork's, unlike Grok Bot's executor manifest: Atlas's WriteCanvas says to
# load the canvas skill first, and only knowledgeWork carries skills (Grok Bot's WriteCanvas holds
# its whole guide in its own description instead).
_DOCUMENTS = frozenset(
    {
        *("WriteDocument", "CheckDocument"),
        *("WriteCanvas", "EditCanvas", "ReadCanvas", "ListCanvases"),
        *("SetCanvasData", "SaveCanvasImage", "WriteDoc", "ReadDoc", "ListDocs"),
    }
)
_SEALED = frozenset({"SubmitFinancialFindings", "SearchFinancialFindings", "ReadRolodexUpload"})
# What computerUse keeps beside its browser: the cloud computer's files and shell.
_COMPUTER_FILES = frozenset(
    {
        *("Read", "SearchFiles", "WriteFile", "EditFile", "Shell", "AwaitShell"),
        "SearchPublishedFiles",
    }
)
# An executor's work, every tool by name: the reads, research, files, shell and the ordinary
# edits a user's request covers. executor and knowledgeWork get these; a registered tool in no
# group reaches no Subagent and fails tests/tools/test_subagent_manifests.py. Why a list by name,
# not a fact on each tool's register: docs/adr/2026-11-14-tools-are-found-by-folder.md.
_WORK = frozenset(
    {
        *("AppendNotionPage", "AwaitShell", "CallDynamicTool", "CheckCampaignMailbox"),
        *("CheckGitHubWrite", "CloneGitHubRepository", "CopyToCloudComputer"),
        *("CreateCampaignCrmNote", "CreateFigmaComment", "CreateLinearComment"),
        *("CreateLinearIssue", "CreateLinearProject", "CreateNotionPage", "DeleteFile"),
        *("DeleteSlackMessage", "DownloadFigmaNode", "DownloadFile", "EditCalendarEvent"),
        *("EditCrmRecord", "EditFile", "EditLinearIssue", "EditLinearProject", "EditNotionPage"),
        *("EditSlackMessage", "FetchConnectedActivity", "FindContacts", "FindFreeTime"),
        *("FindMacContacts", "FindNotionRows", "FindPartnerCompanies"),
        *("FindPartnerCompaniesByPeople", "FindPartnerDecisionMaker", "FindPartnerEmployees"),
        *("FindPartnerHiringCompanies", "FindPartnerJobs", "FindPartnerPeople"),
        *("FindPartnerPersonByEmail", "FindPartnerPersonByPhone", "FindProspectCompanies"),
        *("FindProspectEmails", "FindProspectPhones", "FindProspects", "FindRolodexRoutes"),
        *("FindSlackPeopleAndChannels", "GenerateImage", "GetConnectorStatus", "GetDynamicTools"),
        *("GetPartnerCompanyDomain", "GetPartnerCompanyLinkedIn", "GetPartnerEmployeeCountries"),
        *("GetPartnerEmployeeDepartments", "GetPartnerPhone", "GetPartnerStatus"),
        *("GetPartnerWorkEmail", "GetUserVoice", "LeaveLoginCard", "LeaveRolodexNote"),
        *("ListCalendarEvents", "ListFigmaFileItems", "ListFinanceActions"),
        *("ListGitHubRepositories", "ListHackerNewsStories", "ListInstantlyCampaigns"),
        *("ListInstantlyReplies", "ListLinearComments", "ListLinkedInCompanyPosts"),
        *("ListMacFolder", "ListMachines", "ListMessagingEvents", "ListNotionBlocks"),
        *("ListPartnerCompanyJobs", "ListPolymarketEvents", "ListRolodexHistory"),
        *("ListRolodexLinks", "ListSubredditPosts", "ListTikTokComments", "ListTikTokVideos"),
        *("ListXUserPosts", "ListXquikUserPosts", "ListYouTubeComments"),
        *("ListYouTubePlaylistVideos", "PublishFile", "PublishGitHubBranch", "ReactToSlackMessage"),
        *("Read", "ReadBriefTranscript", "ReadCampaign", "ReadConnectedFile", "ReadEmailThread"),
        *("ReadFeed", "ReadFigmaFile", "ReadGlance", "ReadHackerNewsItem", "ReadLinearIssue"),
        *("ReadLinearProject", "ReadLinkedInCompany", "ReadLinkedInProfile"),
        *("ReadMeetingTranscript", "ReadMessageFile", "ReadNotionPage", "ReadPartnerCompany"),
        *("ReadPartnerPerson", "ReadPartnerResult", "ReadPolymarketItem"),
        *("ReadPolymarketOrderBook", "ReadProspectList", "ReadRedditPost", "ReadRetainedSource"),
        *("ReadRolodexFile", "ReadRolodexIndex", "ReadSlackConversation", "ReadTikTokProfile"),
        *("ReadTikTokTranscript", "ReadTikTokVideo", "ReadTrail", "ReadTranscript", "ReadUiMap"),
        *("ReadXPost", "ReadXThread", "ReadXquikPost", "ReadXquikThread", "ReadYouTubeItem"),
        *("ReadYouTubeTranscript", "RecallMemory", "RecordCampaignInCrm", "ReportSignedIn"),
        *("RetryCampaignCrmNote", "RunAppAction", "RunCampaignStep", "RunFinanceRead"),
        *("RunGoogleMethod", "RunMicrosoftMethod", "SaveEmailDraft", "SearchAppActions"),
        *("SearchCampaignOutcomes", "SearchConnectedFiles", "SearchEmailThreads", "SearchFiles"),
        *("SearchGlances", "SearchGoogleMethods", "SearchHackerNews", "SearchLinear"),
        *("SearchMacFiles", "SearchMicrosoftMethods", "SearchNotion", "SearchPastChats"),
        *("SearchPublishedFiles", "SearchReddit", "SearchRolodex", "SearchSlack", "SearchTikTok"),
        *("SearchX", "SearchXquik", "SearchYouTube", "SetSlackStatus", "SetWritingFirst"),
        *("SettleRolodexNote", "Shell", "ShowInfoCards", "SubmitUserFact", "UpdateCampaignPerson"),
        *("UpdateCampaignReply", "UploadFile", "WebFetch", "WebSearch", "WriteFile"),
    }
)

_ONLY_THE_PARENT_TALKS = (
    "Only the main agent talks to the user; a Subagent reports in its final message."
)
_RUN_CONTROL = (
    "A run's own controls belong to the run Atlas started; a Subagent reports in its final message."
)
_UNDER_THE_USERS_NAME = (
    "Messages under the user's name need the approval only the main agent can collect; a Subagent "
    "brings back the exact draft."
)
_CAMPAIGNS = "Campaigns change only in the main agent's run, where their cards reach the user."
_PAYS = (
    "Money and paid services need the user's approval in chat, which only the main agent can ask "
    "for."
)
_PROSPECTS = (
    "Prospect lists change only in the main agent's run, where their cost cards reach the user."
)
_DRIVES_BROWSER = (
    "Browser and desktop driving belongs to the computerUse Subagent the main agent starts."
)
_KEEPS = (
    "Memory, routines, Open items, skills, briefs, connector instructions and the Rolodex change "
    "only through the main agent, which owns the conversation."
)
_LOADS_SKILLS = (
    "The main agent loads the skills a task needs and passes the steps along; only knowledgeWork "
    "carries skills of its own."
)
_NO_NESTING = "Subagents don't start Subagents; the main agent fans work out."
_HANDS_OFF_CODE = (
    "Only the main agent hands repository work to a coding job; a Subagent reports what the work "
    "needs."
)
_PRIVATE = (
    "The main agent passes along the facts a task needs; Subagents don't browse the user's private "
    "messages and notes."
)
_USER_COMPUTER = "Changing files on the user's computer happens at the user's word, in chat."
_DECKS = (
    "Decks, sheets, documents and Canvases are knowledgeWork's; the main agent starts one for them."
)
_RECORDS = "Recording a demo is the main agent's, which shows it to the user."
_SEALED_RUNS = "These belong to the sealed runs Atlas starts on its own for them."
_ON_THE_PAGE = (
    "computerUse works on the page in front of it; the main agent passes any facts it needs."
)
_OWN_COMPUTER = (
    "userComputerUse works on the screen of the user's computer; the main agent passes any facts "
    "it needs."
)
_DRIVES_USERS_COMPUTER = (
    "Driving apps on the user's own computer belongs to the userComputerUse Subagent the main "
    "agent starts in a chat."
)
_NOT_THE_CLOUD_COMPUTER = (
    "userComputerUse drives the user's computer, not the cloud computer; computerUse drives the "
    "cloud computer."
)
_NOBODY_THERE = (
    "A routine's or a brief's run has nobody there to answer; it reports what it needs and Atlas "
    "asks."
)
_NOT_A_ROUTINES = "A routine's run has chat's tools less what needs the user there; this isn't one."
_NOT_A_CHECKS = "An Open item's check has Atlas's own work tools; this isn't one."
_NOT_A_BRIEFS = (
    "A brief's run has a routine run's tools less its run controls, since it ends with the brief; "
    "this isn't one."
)
_VALUES_ONLY = "The financial Subagent researches a card's value and changes nothing."
_NO_TOOLS = (
    "A video Subagent is a single review pass over the video it is handed and holds no tools."
)


def _common() -> tuple[tuple[str, frozenset[str]], ...]:
    """The groups the working types (executor, knowledgeWork, computerUse, userComputerUse) all
    withhold, in order: the first that names a tool gives its reason. The recordings are the
    tools' own declarations (`browser_state.on_the_screen`), asked once the tools have
    registered."""
    return (
        (_ONLY_THE_PARENT_TALKS, _TALKS_TO_THE_USER),
        (
            "Only the user's own current chat may use saved secrets or ask for private values.",
            USERS_SIGN_INS,
        ),
        (_RUN_CONTROL, _RUN_CONTROLS),
        (_UNDER_THE_USERS_NAME, _SENDS),
        (_CAMPAIGNS, _CAMPAIGN_CHANGES),
        (_PAYS, _MONEY),
        (_PROSPECTS, _PROSPECT_CHANGES),
        (_KEEPS, _KEEPS_ATLAS),
        (_NO_NESTING, SUBAGENT_TOOLS | {"TodoWrite"}),
        (_HANDS_OFF_CODE, frozenset({CODING_AGENT})),
        (_PRIVATE, _PRIVATE_MESSAGES),
        (_USER_COMPUTER, _USER_COMPUTER_CHANGES),
        (_RECORDS, on_the_screen("recording")),
        (_SEALED_RUNS, _SEALED),
        (_DRIVES_USERS_COMPUTER, DRIVES_THE_USERS_COMPUTER),
    )


def _browser() -> frozenset[str]:
    """The browser and the screen a computerUse Subagent drives: every tool that works the cloud
    computer's screen (`browser_state.on_the_screen`) but its recordings, the user's sign-ins and
    handing the user the screen."""
    on_it = on_the_screen("page input", "browser", "desktop", "screenshot")
    return on_it - USERS_SIGN_INS - _TALKS_TO_THE_USER


def unplaced(catalog: frozenset[str]) -> frozenset[str]:
    """The tools of `catalog` no group names: each goes in `_WORK` when executor and
    knowledgeWork may use it, or in the group whose reason withholds it."""
    grouped = frozenset[str]().union(*(tools for _, tools in _common()))
    return catalog - _WORK - grouped - _browser() - _SKILLS - _DOCUMENTS


def manifests(catalog: frozenset[str]) -> dict[SubagentType | BackgroundType, Manifest]:
    """Every type's manifest over `catalog`, the registered tools: the groups above, each tool
    named in one of them, and an executor's work (`_WORK`)."""
    common = _common()
    browser = _browser()
    grouped = frozenset[str]().union(*(tools for _, tools in common))
    work = (catalog & _WORK) - grouped - browser - _SKILLS - _DOCUMENTS
    return {
        "executor": _manifest(
            catalog,
            work,
            *common,
            (_DRIVES_BROWSER, browser),
            (_LOADS_SKILLS, _SKILLS),
            (_DECKS, _DOCUMENTS),
        ),
        "knowledgeWork": _manifest(
            catalog, work | _DOCUMENTS | _SKILLS, *common, (_DRIVES_BROWSER, browser)
        ),
        "computerUse": _manifest(
            catalog,
            browser | _COMPUTER_FILES,
            *common,
            (_ON_THE_PAGE, work | _SKILLS | _DOCUMENTS | frozenset(ROLODEX_READS)),
        ),
        "userComputerUse": _manifest(
            catalog,
            DRIVES_THE_USERS_COMPUTER,
            *common,
            (_NOT_THE_CLOUD_COMPUTER, browser | _COMPUTER_FILES),
            (_OWN_COMPUTER, work | _SKILLS | _DOCUMENTS),
        ),
        "watchVideo": _manifest(catalog, frozenset(), (_NO_TOOLS, catalog)),
        "videoReview": _manifest(catalog, frozenset(), (_NO_TOOLS, catalog)),
        "routineRun": _manifest(
            catalog,
            frozenset(tools_in("routine")),
            (_NOBODY_THERE, _TALKS_TO_THE_USER | NEEDS_THE_USER_THERE),
            (_NOT_A_ROUTINES, catalog),
        ),
        "openItemCheck": _manifest(
            catalog, frozenset(tools_in("proactive")), (_NOT_A_CHECKS, catalog)
        ),
        "brief": _manifest(
            catalog,
            frozenset(tools_in("brief")),
            (_NOBODY_THERE, _TALKS_TO_THE_USER | NEEDS_THE_USER_THERE),
            (_NOT_A_BRIEFS, catalog),
        ),
        "financial": _manifest(catalog, frozenset(tools_in("financial")), (_VALUES_ONLY, catalog)),
    }


# What a readonly Subagent still lacks of the tools that change nothing outside Atlas: a draft
# in the user's mailbox, a file handed on, a file written, patched, copied, exported or
# deleted, and a picture made.
_LEAVES_SOMETHING = frozenset(
    {
        *("SaveEmailDraft", "PublishFile"),
        *("WriteFile", "EditFile", "DeleteFile", "CopyToCloudComputer", "DownloadFile"),
        *("DownloadFigmaNode", "GenerateImage"),
    }
)
_READONLY = "A readonly Subagent changes nothing; the main agent makes any change itself."
# What a readonly Subagent keeps though it could change something, as Grok Bot's readonly
# executor keeps Shell, told in its prompt to modify nothing: its commands look (on the user's
# Mac only ever, in its sealed box), and Auto Review still checks each on the cloud computer.
_READONLY_KEEPS = frozenset({"Shell", "AwaitShell"})


def readonly_manifest(manifest: Manifest, changes: Callable[[str], bool]) -> Manifest:
    """`manifest` for a readonly Subagent: every tool it gives that `changes` something, or that
    leaves something behind, withheld too, but Shell (`_READONLY_KEEPS`)."""
    lacked = (
        frozenset(tool for tool in manifest.gives if changes(tool))
        | (manifest.gives & _LEAVES_SOMETHING)
    ) - _READONLY_KEEPS
    return Manifest(manifest.gives - lacked, (Withheld(_READONLY, lacked), *manifest.withheld))


def _manifest(
    catalog: frozenset[str], gives: frozenset[str], *groups: tuple[str, frozenset[str]]
) -> Manifest:
    """`gives` of `catalog`, and the rest withheld by the first group that names it."""
    gives, placed, withheld = gives & catalog, gives & catalog, list[Withheld]()
    for reason, tools in groups:
        if lacked := (tools & catalog) - placed:
            withheld.append(Withheld(reason, lacked))
            placed |= lacked
    return Manifest(gives, tuple(withheld))
