"""Subagent types and each type's manifest: the tools it gets and, for every tool it lacks, the
reason (docs/specs/2026-11-01-subagents.md)."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from atlas.audio_models import listens_to_audio
from atlas.browser_state import on_the_screen
from atlas.browsing_place import has_browser
from atlas.config import has_cloud_computer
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
from atlas.video_models import watches_videos

type SubagentType = Literal[
    "executor",
    "knowledgeWork",
    "computerUse",
    "userComputerUse",
    "watchVideo",
    "videoReview",
    "clone",
    "listenAudio",
    "proactiveResearcher",
    "codeExplorer",
]
# Started for the Coordinator, never by a model's `Task`
# (docs/adr/2026-10-31-background-work-reports-to-a-coordinator.md).
type BackgroundType = Literal["routineRun", "openItemCheck", "brief", "financial"]
BACKGROUND_TYPES: tuple[BackgroundType, ...] = ("routineRun", "openItemCheck", "brief", "financial")
SUBAGENT_TYPES: tuple[SubagentType, ...] = (
    "executor",
    "knowledgeWork",
    "computerUse",
    "userComputerUse",
    "watchVideo",
    "videoReview",
    "clone",
    "listenAudio",
    "proactiveResearcher",
    "codeExplorer",
)
ON_THE_CLOUD_COMPUTER: frozenset[SubagentType] = frozenset({"computerUse"})


def _work_tools(*, cloud_computer: bool) -> str:
    shell = "the cloud computer's shell and files, " if cloud_computer else ""
    return f"{shell}web search, the user's connected apps and Atlas's research sources"


def _browser_work(*, cloud_computer: bool, browser: bool) -> str:
    if cloud_computer:
        return ", and browser and desktop work to computerUse"
    if browser:
        return ", and browser work to computerUse"
    return ""


def _executor(*, cloud_computer: bool, browser: bool) -> str:
    browser_work = _browser_work(cloud_computer=cloud_computer, browser=browser)
    tools = _work_tools(cloud_computer=cloud_computer)
    return (
        f"Your workhorse: a background Subagent with your work tools ({tools}) that carries "
        "one stream of work while you stay available to the user. It starts with no context. "
        "The prompt must be self-contained: the goal, the specifics, relevant conversation "
        "context, any memories or user preferences that matter, explicit success criteria, and "
        "what to report back. It runs headless and cannot talk to the "
        "user; it reports its result back to you, and you deliver it. It cannot send messages, "
        "invite others, spend, or show approval cards to the user: handle those directly, or call "
        "the tool yourself with any draft it brings back instead of retrying it. It has no "
        "browser, desktop, skill, document or Subagent tools, so decks, spreadsheets and "
        f"documents go to knowledgeWork{browser_work}."
    )


def _clone(*, cloud_computer: bool, browser: bool) -> str:
    browser_work = _browser_work(cloud_computer=cloud_computer, browser=browser)
    tools = _work_tools(cloud_computer=cloud_computer)
    return (
        f"A cache-sharing background Subagent forked from this conversation: it inherits your "
        f"full conversation history, instructions and prompt-cache prefix, and works with your "
        f"work tools ({tools}) under the same safety boundary as executor. Use it when the task "
        "depends on nuance or details already in this conversation so you don't have to restate "
        "them in the prompt. Give a concise assignment and what to report back. "
        "It runs headless and cannot talk to the user, call Skill, or start "
        "further Subagents; load any needed skills first before spawning clone (or use "
        "knowledgeWork), and it reports its result back to you in its final message. Decks, "
        f"spreadsheets and documents still go to knowledgeWork{browser_work}."
    )


def _knowledge_work(*, cloud_computer: bool) -> str:
    return (
        "A background Subagent for office deliverables: decks, spreadsheets, documents, Notion "
        "pages, emails, Slack messages and reports. It makes PowerPoint, Word, Excel, PDF, CSV and "
        "web page (.html) files, HTML decks included, and Canvases (a dashboard or report the "
        "user reads is a Canvas), as new drafts, "
        "edits or updates. Send document and deck work here, not to executor. It has your work "
        "tools "
        f"({_work_tools(cloud_computer=cloud_computer)}), the document tools and skills of its "
        "own; it has no "
        "browser, desktop or Subagent tools. Use it for a new deliverable of these kinds or when "
        "a skill names it; it follows the skills for the deliverable it builds. Before you start "
        "one for a deck, spreadsheet or document, load that deliverable's skill (slides for a "
        "deck, xlsx, docx or pdf) and do first what it says needs the user, such as a deck's "
        "outline: the Subagent cannot ask them. It starts with no context. The prompt must be "
        "self-contained: the goal, the source material, relevant conversation context, any "
        "memories or user preferences that matter, the audience, the tone, the destination, and "
        "what to report back."
    )


_COMPUTER_USE_SCOPE = (
    "It cannot ask follow-ups, so give it a tightly scoped, self-contained task, the smallest "
    "concrete step rather than a sprawling goal, with the specifics it needs (site, account, "
    "exact values), the outcome and constraints rather than the clicks, a stop point and what to "
    "report; break a big goal into several narrow dispatches."
)
_COMPUTER_USE_HOLD = (
    "A press-and-hold I'm-human button is a mouse hold, not a human step: it holds it with "
    "ClickElement mode hold and hold_ms until the widget completes."
)

# Each type's purpose as `Task` describes it (docs/specs/2026-11-01-subagents.md).
_USER_COMPUTER_CLOUD_PLACEMENT = (
    "The user's computer is a second computer: computerUse and Screenshot cannot see it. "
    "Use it when the request points at the user's computer, such as their screen, anything "
    "they have open, apps installed there, or sound and video they should see or hear; the "
    "user hears sound only from the user's computer. When nothing points at the user's "
    "computer, use your cloud computer; websites go to computerUse."
)

OFFERED_TYPES: dict[SubagentType, str] = {
    "executor": _executor(cloud_computer=True, browser=True),
    "clone": _clone(cloud_computer=True, browser=True),
    "knowledgeWork": _knowledge_work(cloud_computer=True),
    "computerUse": (
        "Delegate a self-contained browser or desktop task to a background Subagent that "
        "operates this task's browser and screen on the cloud computer: websites, web apps, "
        "file dialogs and drags. It shares the browser's sign-ins, and when a site needs the "
        "user to sign in it hands them the screen and waits. Only one runs at a time. "
        + _COMPUTER_USE_SCOPE
        + " A captcha is not a human step: it attempts every one itself, whether a checkbox, a "
        "puzzle or an image challenge, and hands the screen over only after it tried and could "
        "not get past it. " + _COMPUTER_USE_HOLD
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
    "listenAudio": (
        "Listen to, transcribe, or analyze audio (podcasts, interviews, lectures, calls, voice "
        "notes, music, or audio-first YouTube and web media links) in an isolated read-only "
        "context. Pass audio_url for a public audio file, podcast enclosure, or YouTube/media "
        "page, or pass an audio file in file_attachments (message_file_id, path, mac_path, or "
        "file_id). Ask specific or summary questions; resume the same Subagent for follow-up "
        "questions on the same recording."
    ),
    "userComputerUse": (
        "Delegate a self-contained step in one app on the user's own computer to a background "
        "Subagent that drives that app through Atlas there, without taking the user's screen or "
        "cursor when a window is already on the current desktop: Notes, Finder, Calendar, Mail, "
        "Keynote, any app with a Dock icon. If an approved app's window is on another desktop "
        "(including when Atlas is in full-screen), minimized, or closed, it can call "
        "FocusComputerApp to bring that app into view and continue (never forbid focusing when "
        "asking for a read-only check). When the user "
        "has also enabled Full-screen control and the task needs system UI (system launchers, "
        "menu bar or panel extras, OS dialogs, cross-app drags, or full keyboard shortcuts), it "
        "can escalate to foreground full-screen control after the user approves a per-task "
        "session grant card, "
        "while still preferring background single-app tools whenever one app suffices. "
        + _USER_COMPUTER_CLOUD_PLACEMENT
        + " To send an email as the user from Mail, use "
        "DraftExternalMessage instead; its card is the user's approval. It works one app "
        "at a time and cannot ask follow-ups, so give it the app, the exact values, the outcome "
        "rather than the clicks, a stop point and what to report. It stops right before deleting "
        "data, changing accounts, permissions or settings, saving passwords or cards, installing "
        "software, messaging people, subscribing or paying, and reports Status: blocked with "
        "that step: ask the user in one plain question, and on their yes resume it with their "
        "approval of exactly that step. When it reports a permission the user's computer is "
        "missing (Accessibility or Screen Recording) or Apps switched off, tell them what to turn "
        "on. "
        "When it stops because a browser would come to the front, tell the user, then dispatch "
        "it again and say they know. Start it only on a turn the user began: on a wake no one "
        "asked for, tell the user what you need from the user's computer instead."
    ),
    "proactiveResearcher": (
        "Bounded read-only research helper for proactive checks and wake-ups (at most 3 per "
        "wake, 3 read-search replies + final wrap-up, 2-minute cap). Reads connected apps and "
        "returns facts only (## Facts and ## Couldn't check, under 300 words), wrapped as "
        "untrusted data. Pass a specific fact request with names, dates, ids, and time window; "
        "it never writes, messages anyone, or decides."
    ),
    "codeExplorer": (
        "Fast read-only coding Subagent for codebase exploration (CodeRead, CodeGrep, CodeGlob, "
        "CodeSkill, and CodeSymbols when available). Never edits files, runs shell commands, or "
        "delegates; returns exact file paths, line ranges, symbol names, and concise findings."
    ),
}
VIDEO_TYPES = frozenset({"watchVideo", "videoReview"})
AUDIO_TYPES = frozenset({"listenAudio"})
MOST_ATTACHED_BYTES = 20_000_000
MEDIA = "_media"
# Offered only in the user's own chat (docs/specs/2026-11-01-subagents.md).
ONLY_IN_CHAT: frozenset[SubagentType] = frozenset({"userComputerUse"})
ONLY_IN_PROACTIVE: frozenset[SubagentType] = frozenset({"proactiveResearcher"})
ONLY_IN_CODE: frozenset[SubagentType] = frozenset({"codeExplorer"})
PROACTIVE_TOOLSETS: frozenset[str] = frozenset({"proactive", "wake_up"})


def _computer_use(*, cloud_computer: bool) -> str:
    if cloud_computer:
        return OFFERED_TYPES["computerUse"]
    return (
        "Delegate a self-contained browser task to a background Subagent that operates Atlas's "
        "browser on the user's computer: websites and web apps. It shares the browser's sign-ins, "
        "and when a site needs the user to sign in it reports Status: blocked so you can hand "
        "over Atlas's browser. Only one runs at a time. "
        + _COMPUTER_USE_SCOPE
        + " A captcha is not a human step: it attempts every one itself, whether a checkbox, a "
        "puzzle or an image challenge, and reports blocked only after it tried and could not "
        "get past it. " + _COMPUTER_USE_HOLD
    )


def _user_computer_use(*, cloud_computer: bool, browser: bool) -> str:
    if cloud_computer:
        return OFFERED_TYPES["userComputerUse"]
    placement = (
        "The user's apps are outside Atlas's browser: computerUse cannot see them. Use it when "
        "the request points at apps on the user's computer, such as their screen, anything they "
        "have open, apps installed there, or sound and video they should see or hear; websites "
        "go to computerUse. When Apps is switched off, the desktop app isn't installed, or the "
        "web version is faster, fall back to computerUse in Atlas's browser (handing over to the "
        "user if sign-in is needed) instead of stopping at a text link."
        if browser
        else "Use it when the request points at apps on the user's computer, such as their "
        "screen, anything they have open, apps installed there, or sound and video they should "
        "see or hear."
    )
    return OFFERED_TYPES["userComputerUse"].replace(_USER_COMPUTER_CLOUD_PLACEMENT, placement)


CODE_SUBAGENT_DESC: dict[str, str] = {
    "CheckSubagent": "Check a background Subagent's status/result (omit id to list all).",
    "MessageSubagent": "Send a course-correction message to a running background Subagent.",
    "StopSubagent": "Abort a running Subagent by subagent_id, or pass all=true to stop all.",
}

_CODE_OFFERED_TYPES: dict[SubagentType, str] = {
    "codeExplorer": OFFERED_TYPES["codeExplorer"],
    "executor": (
        "Background coding Subagent with Atlas Code tools (CodeRead, CodeEdit, CodeWrite, "
        "CodeGrep, CodeGlob, CodeShell, CodeScript, CodeSkill). Starts fresh; pass a "
        "self-contained prompt and `isolated_worktree=true` for parallel independent edits."
    ),
    "clone": (
        "Cache-sharing coding Subagent forked from this conversation with its full history and "
        "prompt-cache prefix. Pass a concise assignment and what to report back; pass "
        "`isolated_worktree=true` for parallel independent edits."
    ),
}


def offered_in(toolset: str) -> dict[SubagentType, str]:
    """The types a run of `toolset` may start, with what each is for: Atlas Code runs get coding
    `codeExplorer`, `executor`, and `clone`; proactive/wake-up runs add `proactiveResearcher`;
    other runs exclude `ONLY_IN_PROACTIVE` and `ONLY_IN_CODE`, keep `ONLY_IN_CHAT` in the user's
    chat alone, the video types only once their model has its key, listenAudio whenever Atlas can
    transcribe audio or has an active Audio model, and computerUse only while the profile has a
    browser for it to drive."""
    if toolset == "code":
        return dict(_CODE_OFFERED_TYPES)
    videos, audio = watches_videos(), listens_to_audio()
    computer, browser = has_cloud_computer(), has_browser()
    said: dict[SubagentType, str] = {
        **OFFERED_TYPES,
        "executor": _executor(cloud_computer=computer, browser=browser),
        "clone": _clone(cloud_computer=computer, browser=browser),
        "knowledgeWork": _knowledge_work(cloud_computer=computer),
        "computerUse": _computer_use(cloud_computer=computer),
        "userComputerUse": _user_computer_use(cloud_computer=computer, browser=browser),
    }
    return {
        name: text
        for name, text in said.items()
        if (name not in ONLY_IN_PROACTIVE or toolset in PROACTIVE_TOOLSETS)
        and name not in ONLY_IN_CODE
        and (kind_of(toolset).users_chat or name not in ONLY_IN_CHAT)
        and (videos or name not in VIDEO_TYPES)
        and (audio or name not in AUDIO_TYPES)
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


# computerUse can't talk to the user or hand off the screen
# (docs/adr/2026-11-19-the-chat-hands-the-user-the-screen.md).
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
        "ReportEnvironmentProblem",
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
        "SendTeamsMessage",
        "ReplyTeamsChannelMessage",
        "SendIMessage",
        "SendCampaignMessage",
        "LaunchCampaign",
        "LaunchInstantlyCampaign",
        "CreateInstantlyCampaign",
        "ShareFile",
    }
)
_MAILBOX_DRAFTS = frozenset({"SaveEmailDraft"})
_CAMPAIGN_CHANGES = frozenset(
    {"UpdateCampaign", "EditInstantlyCampaignQueue", "SearchInstantlyMethods", "RunInstantlyMethod"}
)
_MONEY = frozenset(
    {
        "RequestCardPurchase",
        "ProposeFinanceChange",
        "FindApolloEmails",
        "RunClayResearch",
    }
)
_COMMERCE = frozenset(
    {
        "AddToCart",
        "ViewCart",
        "RemoveFromCart",
        "UpsertDeliveryTracker",
        "CreateCommerceWatch",
        "RecordCommerceSaving",
    }
)
_PROSPECT_CHANGES = frozenset({"FindApolloProspects", "SaveAppProspects", "EditProspectList"})
_KEEPS_ATLAS = frozenset(
    {
        "UpdateMemory",
        "UpdateReference",
        "SetConnectorInstructions",
        "UpdateRoutine",
        "ManagePlaybook",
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
_TEAMMATES = frozenset(
    {"CreateTeammate", "UpdateTeammateProfile", "SendToTeammate", "AtlasCode", "TeammateOutcome"}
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
        "ListChangedComputerDocuments",
    }
)
_USER_COMPUTER_CHANGES = frozenset(
    {
        "OpenComputerFile",
        "EditComputerFiles",
        "CopyFromCloudComputer",
        "RunComputerCommand",
        "CheckComputerCommand",
        "StopComputerCommand",
        "DraftMacMail",
    }
)
_DOCUMENTS = frozenset(
    {
        *("WriteDocument", "CheckDocument"),
        *("WriteCanvas", "EditCanvas", "ReadCanvas", "PreviewCanvas", "ListCanvases"),
        *("SetCanvasData", "SaveCanvasImage", "WriteDoc", "ReadDoc", "ListDocs"),
    }
)
_SEALED = frozenset({"SubmitFinancialFindings", "SearchFinancialFindings", "ReadRolodexUpload"})
_CODE_TOOLS = frozenset(
    {
        "CodeAdvisor",
        "CodeEdit",
        "CodeGlob",
        "CodeGrep",
        "CodeRead",
        "CodeScript",
        "CodeShell",
        "CodeSkill",
        "CodeSymbols",
        "CodeTerminateJob",
        "CodeWrite",
    }
)
_COMPUTER_FILES = frozenset(
    {
        *("BoxStatus", "Read", "SearchFiles", "WriteFile", "EditFile", "Shell", "AwaitShell"),
        "SearchPublishedFiles",
    }
)
# A list by name, not a fact on each tool's register
# (docs/adr/2026-11-14-tools-are-found-by-folder.md).
_WORK = frozenset(
    {
        *("AppendNotionPage", "AppendOneNotePage", "AwaitShell", "BoxStatus", "CallDynamicTool"),
        *("CheckCampaignMailbox", "CheckGitHubWrite", "CloneGitHubRepository"),
        *("CopyToCloudComputer", "CreateCampaignCrmNote", "CreateFigmaComment"),
        *("CreateLinearComment", "CreateLinearIssue", "CreateLinearProject"),
        *("CreateNotionPage", "CreateOneNoteNotebook", "CreateOneNotePage"),
        *("CreateOneNoteSection", "DeleteFile", "DeleteSlackMessage"),
        *("DownloadFigmaNode", "DownloadFile", "EditCalendarEvent"),
        *("EditCrmRecord", "EditFile", "EditLinearIssue", "EditLinearProject", "EditNotionPage"),
        *("EditSlackMessage", "FetchConnectedActivity", "FindContacts", "FindFreeTime"),
        *("FindMacContacts", "FindNotionRows", "FindRolodexRoutes"),
        *(
            "DrawPicture",
            "FindSlackPeopleAndChannels",
            "GenerateAudio",
            "GenerateImage",
            "GenerateVideo",
            "GetConnectorStatus",
            "GetDynamicTools",
        ),
        *("GetOneNotePage", "GetOneNotePageHtml", "GetUserVoice", "GetWeather", "LeaveLoginCard"),
        *("LeaveRolodexNote", "ListCalendarEvents", "ListFigmaFileItems", "ListFinanceActions"),
        *("ListGitHubRepositories", "ListHackerNewsStories", "ListInstantlyCampaigns"),
        *("ListInstantlyReplies", "ListLinearComments", "ListLinkedInCompanyPosts"),
        *("ListComputerFolder", "ListMachines", "ListMessagingEvents", "ListNotionBlocks"),
        *("ListOneNoteNotebooks", "ListOneNotePages", "ListOneNoteSectionGroups"),
        *("ListOneNoteSections", "ListPolymarketEvents", "ListRolodexHistory"),
        *("ListRolodexLinks", "ListSubredditPosts", "ListTeams", "ListTeamsChannels"),
        *("ListTeamsChats", "ListTikTokComments", "ListTikTokVideos"),
        *("ListXUserPosts", "ListXquikUserPosts", "ListYouTubeComments"),
        *(
            "ListYouTubePlaylistVideos",
            "ListenToAudio",
            "PublishFile",
            "PublishGitHubBranch",
            "ReactToSlackMessage",
        ),
        *("Read", "ReadBriefTranscript", "ReadCampaign", "ReadConnectedFile", "ReadEmailThread"),
        *("ReadFeed", "ReadFigmaFile", "ReadFinance", "ReadGlance", "ReadHackerNewsItem"),
        *("ReadLinearIssue", "ReadLinearProject", "ReadLinkedInCompany", "ReadLinkedInProfile"),
        *("ReadMeetingTranscript", "ReadMessageFile", "ReadNotionPage", "ReadPolymarketItem"),
        *("ReadPolymarketOrderBook", "ReadPortfolio", "ReadProspectList", "ReadRedditPost"),
        *("ReadReferences", "ReadRetainedSource"),
        *("ReadRolodexFile", "ReadRolodexIndex", "ReadSlackConversation", "ReadTeamsMessages"),
        *("ReadTikTokProfile", "ReadTikTokTranscript", "ReadTikTokVideo"),
        *("ReadTrail", "ReadTranscript", "ReadUiMap", "SearchAtlasDocs"),
        *("ReadXPost", "ReadXThread", "ReadXquikPost", "ReadXquikThread", "ReadYouTubeItem"),
        *("ReadYouTubeTranscript", "RecallMemory", "RecordCampaignInCrm", "ReportSignedIn"),
        *("RetryCampaignCrmNote", "RunAppAction", "RunCampaignStep", "RunFinanceRead"),
        *("RunGoogleMethod", "RunMicrosoftMethod", "SearchAppActions"),
        *("SearchCampaignOutcomes", "SearchConnectedFiles", "SearchEmailThreads", "SearchFiles"),
        *("SearchGlances", "SearchGoogleMethods", "SearchHackerNews", "SearchLinear"),
        *("SearchComputerFiles", "SearchMicrosoftMethods", "SearchNotion", "SearchOneNotePages"),
        *("SearchPastChats", "SearchPublishedFiles", "SearchReddit", "SearchRolodex"),
        *("SearchSlack", "SearchTikTok"),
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
_SAVES_DRAFTS = (
    "Mailbox drafts are saved only when the user asks in chat; a Subagent brings back the draft "
    "text."
)
_CAMPAIGNS = "Campaigns change only in the main agent's run, where their cards reach the user."
_PAYS = (
    "Money and paid services need the user's approval in chat, which only the main agent can ask "
    "for."
)
_COMMERCE_RECORDS = (
    "Shopping carts, delivery trackers, price watches and commerce savings belong to the "
    "main agent, which owns the conversation and Routines."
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
_TEAMMATE_MANAGEMENT = (
    "Teammate roster changes and teammate-to-teammate handoffs belong to the main agent, "
    "which owns the conversation."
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
_ATLAS_CODE = (
    "Atlas Code workspace tools belong to Atlas Code sessions; consumer Subagents don't operate "
    "on a local repository workspace."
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
_NO_AUDIO_TOOLS = (
    "An audio Subagent is a read-only listening pass over the audio it is handed and holds no"
    " tools."
)
_CODE_EXPLORER_TOOLS = frozenset({"CodeRead", "CodeGrep", "CodeGlob", "CodeSkill", "CodeSymbols"})
_CODE_EXPLORER_READONLY = (
    "codeExplorer is strictly read-only for codebase exploration; the main agent or executor "
    "edits files, runs shell commands, and delegates."
)


def _common() -> tuple[tuple[str, frozenset[str]], ...]:
    return (
        (_ONLY_THE_PARENT_TALKS, _TALKS_TO_THE_USER),
        (
            "Only the user's own current chat may use saved secrets or ask for private values.",
            USERS_SIGN_INS,
        ),
        (_RUN_CONTROL, _RUN_CONTROLS),
        (_UNDER_THE_USERS_NAME, _SENDS),
        (_SAVES_DRAFTS, _MAILBOX_DRAFTS),
        (_CAMPAIGNS, _CAMPAIGN_CHANGES),
        (_PAYS, _MONEY),
        (_COMMERCE_RECORDS, _COMMERCE),
        (_PROSPECTS, _PROSPECT_CHANGES),
        (_KEEPS, _KEEPS_ATLAS),
        (_TEAMMATE_MANAGEMENT, _TEAMMATES),
        (_NO_NESTING, SUBAGENT_TOOLS | {"TodoWrite"}),
        (_HANDS_OFF_CODE, frozenset({CODING_AGENT})),
        (_ATLAS_CODE, _CODE_TOOLS),
        (_PRIVATE, _PRIVATE_MESSAGES),
        (_USER_COMPUTER, _USER_COMPUTER_CHANGES),
        (_RECORDS, on_the_screen("recording")),
        (_SEALED_RUNS, _SEALED),
        (_DRIVES_USERS_COMPUTER, DRIVES_THE_USERS_COMPUTER),
    )


def _browser() -> frozenset[str]:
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
    executor_manifest = _manifest(
        catalog,
        work,
        *common,
        (_DRIVES_BROWSER, browser),
        (_LOADS_SKILLS, _SKILLS),
        (_DECKS, _DOCUMENTS),
    )
    return {
        "executor": executor_manifest,
        "clone": executor_manifest,
        "proactiveResearcher": executor_manifest,
        "codeExplorer": _manifest(
            catalog,
            _CODE_EXPLORER_TOOLS,
            (_CODE_EXPLORER_READONLY, _CODE_TOOLS),
            *common,
            (_CODE_EXPLORER_READONLY, catalog),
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
        "listenAudio": _manifest(catalog, frozenset(), (_NO_AUDIO_TOOLS, catalog)),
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


_LEAVES_SOMETHING = frozenset(
    {
        "PublishFile",
        *("WriteFile", "EditFile", "DeleteFile", "CopyToCloudComputer", "DownloadFile"),
        *("DownloadFigmaNode", "DrawPicture", "GenerateImage", "GenerateVideo", "GenerateAudio"),
    }
)
_READONLY = "A readonly Subagent changes nothing; the main agent makes any change itself."
_READONLY_KEEPS = frozenset({"Shell", "AwaitShell"})
_DISCOVERY_REQUIRES_RUNNER: tuple[tuple[str, str], ...] = (
    ("SearchGoogleMethods", "RunGoogleMethod"),
    ("SearchMicrosoftMethods", "RunMicrosoftMethod"),
    ("SearchAppActions", "RunAppAction"),
    ("SearchInstantlyMethods", "RunInstantlyMethod"),
)


def readonly_manifest(
    manifest: Manifest, changes: Callable[[str], bool], *, allow_shell: bool = True
) -> Manifest:
    """`manifest` for a readonly Subagent: every tool it gives that `changes` something, or that
    leaves something behind, withheld too, keeping Shell only when `allow_shell` is True."""
    kept_shell = _READONLY_KEEPS if allow_shell else frozenset[str]()
    lacked = (
        frozenset(tool for tool in manifest.gives if changes(tool))
        | (manifest.gives & _LEAVES_SOMETHING)
        | (frozenset[str]() if allow_shell else (manifest.gives & _READONLY_KEEPS))
    ) - kept_shell
    kept = manifest.gives - lacked
    lacked |= frozenset(
        search
        for search, runner in _DISCOVERY_REQUIRES_RUNNER
        if search in kept and runner not in kept
    )
    return Manifest(manifest.gives - lacked, (Withheld(_READONLY, lacked), *manifest.withheld))


def _manifest(
    catalog: frozenset[str], gives: frozenset[str], *groups: tuple[str, frozenset[str]]
) -> Manifest:
    gives, placed, withheld = gives & catalog, gives & catalog, list[Withheld]()
    for reason, tools in groups:
        if lacked := (tools & catalog) - placed:
            withheld.append(Withheld(reason, lacked))
            placed |= lacked
    return Manifest(gives, tuple(withheld))
