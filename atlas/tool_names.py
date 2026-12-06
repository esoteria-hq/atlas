"""The one map of old tool names: each name a tool had before it took
its present format, with the name it has now (.scratch/atlas-harness-v2/spec.md, Old tool names).

Everything that can hand the engine a tool name the code no longer uses resolves it here: a stored
session's pinned tools, the model's call (direct or through `CallDynamicTool`), a skill's
`requires_tools`, and Auto Review, which shows the reviewer the old names a saved rule may use.
A leaf, so the skills read it as the tools do. Renaming a tool registers it under its new name and
adds its old name here; code never names an old name anywhere else
(`tests/tools/test_tool_format.py`). A renamed argument is kept here too, by the tool's name now,
so a call made with it, or written with it in a stored session, reads as the tool takes it now.
A tool merged into one with an `action` (an `Update…` tool, or one such as
`MacReadNotes`) keeps, by its old name, the `action` it stands for, so a
call by the old name does what the old tool did.

The old send tools (`SPLIT_SENDS`) each became two: a call of one goes to DraftExternalMessage, or
to the direct send when it asked to send now. Their name alone, as a stored card, block or
permission level keeps it, is the direct send's. The old copy onto the cloud computer
(`SPLIT_COPY`) became two as well, told apart by the file it names. `current_tool_call` is the
one resolver of a call: the name it used and its arguments, as the tool it goes to now takes
them. The old question
tool `ask_user` is a SendToUser widget now (`ASKED_AS_A_WIDGET`): one question with its
options, or what it asked as it was, which SendToUser refuses saying what to send instead.
"""

import json
from collections.abc import Iterable, Mapping
from typing import Any, cast

OLD_TOOL_NAMES: Mapping[str, str] = {
    "subagent_spawn": "Task",
    "subagent_start": "Task",
    "subagent_status": "CheckSubagent",
    "subagent_check": "CheckSubagent",
    "subagent_message": "MessageSubagent",
    "subagent_stop": "StopSubagent",
    "feed_read": "ReadFeed",
    "terminal": "Shell",
    "mac_command_run": "Shell",
    "mac_shell": "RunComputerCommand",
    "mac_shell_check": "CheckComputerCommand",
    "mac_shell_stop": "StopComputerCommand",
    "browser_run_code": "RunBrowserCode",
    "browser_fill_form": "FillBrowserForm",
    "request_secret": "RequestSecret",
    "mac_mail_search": "SearchMacMail",
    "mac_mail_read": "ReadMacMail",
    "mac_mail_draft": "DraftMacMail",
    "canvas_set_data": "SetCanvasData",
    "canvas_image": "SaveCanvasImage",
    "doc_write": "WriteDoc",
    "doc_read": "ReadDoc",
    "doc_list": "ListDocs",
    "image_generate": "GenerateImage",
    "imessage_chats": "ListIMessageConversations",
    "imessage_activity": "ReadIMessageActivity",
    "imessage_attachment": "OpenIMessageAttachment",
    "mac_contacts_find": "FindMacContacts",
    "slack_edit": "EditSlackMessage",
    "slack_delete": "DeleteSlackMessage",
    "slack_react": "ReactToSlackMessage",
    "slack_status": "SetSlackStatus",
    "ui_map": "ReadUiMap",
    "read_file": "Read",
    "mac_file_read": "Read",
    "mac_file_to_cloud_computer": "CopyToCloudComputer",
    "mac_file_save": "CopyFromCloudComputer",
    "routine": "UpdateRoutine",
    "tool_search": "GetDynamicTools",
    "tool_describe": "GetDynamicTools",
    "tool_call": "CallDynamicTool",
    "memory": "UpdateMemory",
    "email_save_draft": "SaveEmailDraft",
    # The direct send: the action the user's permission level, the floor and Auto Review know
    # an old send by. A call of one goes by `current_tool_call`.
    "email_send": "SendEmail",
    "slack_send": "SendSlackMessage",
    "imessage_send": "SendIMessage",
    "rolodex_index": "ReadRolodexIndex",
    "rolodex_search": "SearchRolodex",
    "rolodex_read": "ReadRolodexFile",
    "rolodex_history": "ListRolodexHistory",
    "rolodex_links": "ListRolodexLinks",
    "rolodex_routes": "FindRolodexRoutes",
    "rolodex_write": "UpdateRolodex",
    "rolodex_edit": "UpdateRolodex",
    "rolodex_forget": "UpdateRolodex",
    "rolodex_undo": "UpdateRolodex",
    "rolodex_log": "UpdateRolodex",
    "rolodex_note": "LeaveRolodexNote",
    "rolodex_note_settle": "SettleRolodexNote",
    "rolodex_upload_read": "ReadRolodexUpload",
    # The apps' tools.
    "google_api_search": "SearchGoogleMethods",
    "google_api_call": "RunGoogleMethod",
    "microsoft_api_search": "SearchMicrosoftMethods",
    "microsoft_api_call": "RunMicrosoftMethod",
    "slack_search": "SearchSlack",
    "slack_read": "ReadSlackConversation",
    "slack_find": "FindSlackPeopleAndChannels",
    "notion_search": "SearchNotion",
    "notion_read": "ReadNotionPage",
    "notion_read_blocks": "ListNotionBlocks",
    "notion_query": "FindNotionRows",
    "notion_create": "CreateNotionPage",
    "notion_append": "AppendNotionPage",
    "notion_edit": "EditNotionPage",
    "linear_find": "SearchLinear",
    "linear_issue": "ReadLinearIssue",
    "linear_context": "ReadLinearProject",
    "linear_create_issue": "CreateLinearIssue",
    "linear_update_issue": "EditLinearIssue",
    "linear_comment": "CreateLinearComment",
    "linear_create_project": "CreateLinearProject",
    "linear_update_project": "EditLinearProject",
    "figma_read": "ReadFigmaFile",
    "figma_context": "ListFigmaFileItems",
    "figma_export": "DownloadFigmaNode",
    "figma_comment": "CreateFigmaComment",
    "github_repositories": "ListGitHubRepositories",
    "github_checkout": "CloneGitHubRepository",
    "github_publish": "PublishGitHubBranch",
    "github_reconcile": "CheckGitHubWrite",
    "instantly_api_search": "SearchInstantlyMethods",
    "instantly_api_call": "RunInstantlyMethod",
    "instantly_campaigns": "ListInstantlyCampaigns",
    "instantly_draft_campaign": "CreateInstantlyCampaign",
    "instantly_launch": "LaunchInstantlyCampaign",
    "instantly_replies": "ListInstantlyReplies",
    "finance_actions": "ListFinanceActions",
    "finance_read": "RunFinanceRead",
    "finance_change": "ProposeFinanceChange",
    "finance_buy": "RequestCardPurchase",
    "calendar_events": "ListCalendarEvents",
    "calendar_free_time": "FindFreeTime",
    "calendar_change": "EditCalendarEvent",
    "notes_search": "MacReadNotes",
    "notes_read": "MacReadNotes",
    "notes_create": "MacWriteNotes",
    "notes_append": "MacWriteNotes",
    "imessage_search": "SearchIMessages",
    "imessage_read": "ReadIMessageConversation",
    "obsidian_search": "SearchObsidian",
    "obsidian_read": "ReadObsidianNote",
    "obsidian_create": "CreateObsidianNote",
    "obsidian_append": "AppendObsidianNote",
    "obsidian_edit": "EditObsidianNote",
    "mac_files_search": "SearchComputerFiles",
    "mac_folder_list": "ListComputerFolder",
    "mac_file_open": "OpenMacFile",
    "mac_file_change": "EditMacFiles",
    "email_search": "SearchEmailThreads",
    "email_read_thread": "ReadEmailThread",
    "contacts_find": "FindContacts",
    "meeting_transcript": "ReadMeetingTranscript",
    "connected_files_search": "SearchConnectedFiles",
    "connected_file_read": "ReadConnectedFile",
    "apps_api_search": "SearchAppActions",
    "apps_api_call": "RunAppAction",
    "crm_change": "EditCrmRecord",
    "messaging_events": "ListMessagingEvents",
    "browser_navigate": "OpenUrl",
    "browser_snapshot": "ReadPageElements",
    "browser_read": "ReadPageText",
    "browser_search": "SearchPage",
    "browser_find": "FindPageElements",
    "browser_options": "ListElementOptions",
    "browser_dialog": "AnswerPageDialog",
    "browser_click": "ClickElement",
    "browser_click_pixel": "ClickPoint",
    "browser_drag": "DragElement",
    "browser_drag_pixel": "DragPoint",
    "browser_observe": "LocatePageTarget",
    "browser_fetch_file": "FetchPageFile",
    "browser_propose": "ProposeElementClick",
    "browser_type": "TypeIntoElement",
    "browser_select": "SelectOption",
    "browser_press": "PressKey",
    "browser_scroll": "ScrollPage",
    "browser_back": "GoBack",
    "browser_history": "MoveInHistory",
    "browser_wait": "WaitForPage",
    "browser_downloads": "ListDownloads",
    "browser_diagnostics": "ReadPageDiagnostics",
    "browser_regions": "ListPageRegions",
    "browser_read_region": "ReadPageRegion",
    "browser_tabs": "ManageBrowserTabs",
    "browser_upload": "AttachFileToElement",
    "browser_vision": "LookAtPage",
    "browser_save_pdf": "SavePageAsPdf",
    "computer_action": "Computer",
    "computer_observe": "Computer",
    "computer_screenshot": "Screenshot",
    "computer_open": "OpenCloudComputerApp",
    "computer_record": "RecordScreen",
    "computer_record_recover": "PublishScreenRecording",
    "linkedin_company": "ReadLinkedInCompany",
    "linkedin_posts": "ListLinkedInCompanyPosts",
    "linkedin_profile": "ReadLinkedInProfile",
    "reddit_read": "ReadRedditPost",
    "reddit_search": "SearchReddit",
    "reddit_subreddit": "ListSubredditPosts",
    "tiktok_comments": "ListTikTokComments",
    "tiktok_profile": "ReadTikTokProfile",
    "tiktok_read": "ReadTikTokVideo",
    "tiktok_search": "SearchTikTok",
    "tiktok_transcript": "ReadTikTokTranscript",
    "tiktok_videos": "ListTikTokVideos",
    "x_official_read": "ReadXPost",
    "x_official_search": "SearchX",
    "x_official_thread": "ReadXThread",
    "x_official_timeline": "ListXUserPosts",
    "xquik_read": "ReadXquikPost",
    "xquik_search": "SearchXquik",
    "xquik_thread": "ReadXquikThread",
    "xquik_timeline": "ListXquikUserPosts",
    "youtube_comments": "ListYouTubeComments",
    "youtube_playlist": "ListYouTubePlaylistVideos",
    "youtube_read": "ReadYouTubeItem",
    "youtube_search": "SearchYouTube",
    "youtube_transcript": "ReadYouTubeTranscript",
    "hacker_news_read": "ReadHackerNewsItem",
    "hacker_news_search": "SearchHackerNews",
    "hacker_news_stories": "ListHackerNewsStories",
    "polymarket_events": "ListPolymarketEvents",
    "polymarket_read": "ReadPolymarketItem",
    "polymarket_book": "ReadPolymarketOrderBook",
    "atlas_data_companies": "FindPartnerCompanies",
    "atlas_data_companies_by_people": "FindPartnerCompaniesByPeople",
    "atlas_data_companies_hiring": "FindPartnerHiringCompanies",
    "atlas_data_company": "ReadPartnerCompany",
    "atlas_data_company_domain": "GetPartnerCompanyDomain",
    "atlas_data_company_jobs": "ListPartnerCompanyJobs",
    "atlas_data_company_linkedin": "GetPartnerCompanyLinkedIn",
    "atlas_data_email": "GetPartnerWorkEmail",
    "atlas_data_employee_countries": "GetPartnerEmployeeCountries",
    "atlas_data_employee_departments": "GetPartnerEmployeeDepartments",
    "atlas_data_employees": "FindPartnerEmployees",
    "atlas_data_jobs": "FindPartnerJobs",
    "atlas_data_people": "FindPartnerPeople",
    "atlas_data_person": "ReadPartnerPerson",
    "atlas_data_person_by_email": "FindPartnerPersonByEmail",
    "atlas_data_person_by_phone": "FindPartnerPersonByPhone",
    "atlas_data_phone": "GetPartnerPhone",
    "atlas_data_result": "ReadPartnerResult",
    "atlas_data_status": "GetPartnerStatus",
    "atlas_data_waterfall": "FindPartnerDecisionMaker",
    "atlas_find_companies": "FindProspectCompanies",
    "atlas_find_emails": "FindProspectEmails",
    "atlas_find_people": "FindProspects",
    "atlas_find_phones": "FindProspectPhones",
    "prospect_list": "ReadProspectList",
    "prospects_enrich": "FindApolloEmails",
    "prospects_find": "FindApolloProspects",
    "prospects_import": "SaveAppProspects",
    "prospects_keep": "EditProspectList",
    "prospects_research": "RunClayResearch",
    "atlas_mailbox_renewal": "ProposeMailboxRenewal",
    "business_address_save": "SaveBusinessAddress",
    "sales_quote": "ProposeSalesQuote",
    "your_voice": "GetUserVoice",
    "brief_category": "SetBriefCategory",
    "brief_generate": "GenerateBrief",
    "brief_note": "UpdateBriefNotes",
    "brief_read": "ReadBrief",
    "brief_transcript": "ReadBriefTranscript",
    "campaign_check": "CheckCampaignMailbox",
    "campaign_crm_sync": "RecordCampaignInCrm",
    "campaign_evidence": "SearchCampaignOutcomes",
    "campaign_launch": "LaunchCampaign",
    "campaign_log": "CreateCampaignCrmNote",
    "campaign_prepare": "UpdateCampaignPerson",
    "campaign_progress": "ReadCampaign",
    "campaign_reply": "UpdateCampaignReply",
    "campaign_retry": "RetryCampaignCrmNote",
    "campaign_send": "SendCampaignMessage",
    "campaign_step": "RunCampaignStep",
    "campaign_sync": "EditInstantlyCampaignQueue",
    "canvas_edit": "EditCanvas",
    "canvas_list": "ListCanvases",
    "canvas_read": "ReadCanvas",
    "canvas_write": "WriteCanvas",
    "coordinator_drop": "DropReport",
    "coordinator_rewrite": "RewriteReportRoutine",
    "coordinator_show": "ShowReport",
    "coordinator_stuck": "MarkReportStuck",
    "file_share": "ShareFile",
    "financial_assess": "SubmitFinancialFindings",
    "financial_history": "SearchFinancialFindings",
    "first_discovery_result": "PublishFirstDiscovery",
    "leave_login_card": "LeaveLoginCard",
    "report_signed_in": "ReportSignedIn",
    "memory_you_said": "SubmitUserFact",
    "round_note": "WriteRoundNote",
    "secure_form_remap": "RemapSecureFormFields",
    "source_read": "ReadRetainedSource",
    "standing_checks": "UpdateStandingChecks",
    "open_items": "UpdateOpenItems",
    "proactive_result": "PublishResultCard",
    "routine_progress": "UpdateRoutineProgress",
    "routine_source": "ReadRoutineSource",
    "rule_propose": "ProposeRuleChange",
    "request_user_form": "RequestUserForm",
    "skill_run": "RunSkillHelper",
    "ask_to_connect": "AskToConnect",
    "show_info_cards": "ShowInfoCards",
    "patch": "EditFile",
    "search_files": "SearchFiles",
    "write_file": "WriteFile",
    "delete_file": "DeleteFile",
    "made_files": "SearchPublishedFiles",
    "message_file_read": "ReadMessageFile",
    "artifact_publish": "PublishFile",
    "document_inspect": "CheckDocument",
    "document_create": "WriteDocument",
    "document_edit": "WriteDocument",
    "campaign_plan": "UpdateCampaign",
    "campaign_manage": "UpdateCampaign",
    "todo_list": "TodoWrite",
    "skill_view": "Skill",
    "skill_save": "UpdateSkill",
    "skill_reset": "UpdateSkill",
    "session_search": "SearchPastChats",
    "web_search": "WebSearch",
    "web_extract": "WebFetch",
    "source_status": "GetConnectorStatus",
    "connected_file_save": "UploadFile",
    "browser_ask_user": "RequestTakeOver",
    # A question is a SendToUser widget (`ASKED_AS_A_WIDGET`); outside a chat, AskUserQuestion.
    "ask_user": "SendToUser",
    "vault_list": "ListVaultEntries",
    "vault_save": "SaveVaultEntry",
    "vault_update": "EditVaultEntry",
    "vault_delete": "DeleteVaultEntry",
    "password_manager": "UsePasswordManager",
    "sign_in_code": "EnterSignInCode",
    "browser_fill": "FillVaultLogin",
    # The Drive tools' names before Read and search_files came.
    "files_search": "SearchConnectedFiles",
    "file_read": "ReadConnectedFile",
    "mac_documents_changed": "ListChangedComputerDocuments",
    # The userComputerUse Subagent's tools, which drive an app on the user's own computer.
    "mac_app_list": "ListComputerApps",
    "mac_app_resolve": "FindComputerApp",
    "mac_app_permissions": "CheckComputerAppPermissions",
    "mac_app_state": "ReadComputerAppState",
    "mac_app_screenshot": "LookAtComputerApp",
    "mac_app_click": "ClickInComputerApp",
    "mac_app_drag": "DragInComputerApp",
    "mac_app_move": "HoverInComputerApp",
    "mac_app_scroll": "ScrollInComputerApp",
    "mac_app_key": "PressKeyInComputerApp",
    "mac_app_type": "TypeInComputerApp",
    "mac_app_set_value": "SetComputerAppValue",
    "mac_app_action": "PerformComputerAppAction",
    "mac_app_wait": "WaitForComputerApp",
    # A call of it goes by `current_tool_call` (`SPLIT_COPY`).
    "copy_to_cloud_computer": "CopyToCloudComputer",
    # The Files tools before they served a computer that is no Mac.
    "SearchMacFiles": "SearchComputerFiles",
    "ListMacFolder": "ListComputerFolder",
    "ListChangedMacDocuments": "ListChangedComputerDocuments",
    # The Commands tools before they ran commands on a Windows PC too.
    "RunMacCommand": "RunComputerCommand",
    "CheckMacCommand": "CheckComputerCommand",
    "StopMacCommand": "StopComputerCommand",
    # The Apps tools before they drove an app on a Windows PC too.
    "ListMacApps": "ListComputerApps",
    "FindMacApp": "FindComputerApp",
    "CheckMacAppPermissions": "CheckComputerAppPermissions",
    "ReadMacAppState": "ReadComputerAppState",
    "LookAtMacApp": "LookAtComputerApp",
    "ClickInMacApp": "ClickInComputerApp",
    "DragInMacApp": "DragInComputerApp",
    "HoverInMacApp": "HoverInComputerApp",
    "ScrollInMacApp": "ScrollInComputerApp",
    "PressKeyInMacApp": "PressKeyInComputerApp",
    "TypeInMacApp": "TypeInComputerApp",
    "SetMacAppValue": "SetComputerAppValue",
    "PerformMacAppAction": "PerformComputerAppAction",
    "WaitForMacApp": "WaitForComputerApp",
}

# The namespace each tool was in before it moved, which a call through CallDynamicTool may still
# name: what any of the user's computers serves was in "mac" before "computer" held it.
OLD_NAMESPACES: Mapping[str, str] = {
    "SearchComputerFiles": "mac",
    "ListComputerFolder": "mac",
    "ListChangedComputerDocuments": "mac",
    "ListMachines": "mac",
    "FetchConnectedActivity": "mac",
    "RunComputerCommand": "mac",
    "CheckComputerCommand": "mac",
    "StopComputerCommand": "mac",
    "ListComputerApps": "mac",
    "FindComputerApp": "mac",
    "CheckComputerAppPermissions": "mac",
    "ReadComputerAppState": "mac",
    "LookAtComputerApp": "mac",
    "ClickInComputerApp": "mac",
    "DragInComputerApp": "mac",
    "HoverInComputerApp": "mac",
    "ScrollInComputerApp": "mac",
    "PressKeyInComputerApp": "mac",
    "TypeInComputerApp": "mac",
    "SetComputerAppValue": "mac",
    "PerformComputerAppAction": "mac",
    "WaitForComputerApp": "mac",
}

# The tools that name one of the user's computers by `machineId` (from ListMachines), which they
# once named by `device_id`.
_ON_A_MACHINE = (
    "Shell",
    "Read",
    "CopyFromCloudComputer",
    "SearchComputerFiles",
    "ListComputerFolder",
    "OpenMacFile",
    "EditMacFiles",
    "SearchObsidian",
    "ReadObsidianNote",
    "CreateObsidianNote",
    "AppendObsidianNote",
    "EditObsidianNote",
)

# Each renamed tool's old argument names, by the tool's name now, with the name each has now.
OLD_ARGUMENT_NAMES: Mapping[str, Mapping[str, str]] = {
    "Task": {"attachments": "file_attachments"},
    "CheckSubagent": {"task_id": "subagent_id"},
    "MessageSubagent": {"task_id": "subagent_id", "text": "message"},
    "StopSubagent": {"task_id": "subagent_id"},
    **{tool: {"device_id": "machineId"} for tool in _ON_A_MACHINE},
    "CopyToCloudComputer": {"device_id": "machineId", "path": "computer_path"},
    "DraftExternalMessage": {"text": "body", "files": "attachments"},
    "SendSlackMessage": {"text": "body", "files": "attachments"},
    "SendIMessage": {"text": "body", "files": "attachments"},
    # The old `event` held an app event's fields, which a trigger with no type is read as.
    "UpdateRoutine": {"instruction": "prompt", "event": "trigger"},
    "TodoWrite": {"items": "todos"},
    "WebSearch": {"query": "search_term"},
    "GetConnectorStatus": {"provider": "server_id"},
}

# The arguments an old name stands for: a tool merged into one with an `action` is that action.
# The old name's action wins over one its call gives, since the old tool did nothing else.
OLD_TOOL_ACTIONS: Mapping[str, Mapping[str, str]] = {
    "rolodex_write": {"action": "write"},
    "rolodex_edit": {"action": "edit"},
    "rolodex_forget": {"action": "forget"},
    "rolodex_undo": {"action": "undo"},
    "rolodex_log": {"action": "log"},
    # A look at the screen; computer_action's calls name their own input.
    "computer_observe": {"action": "screenshot"},
    "notes_search": {"action": "search"},
    "notes_read": {"action": "read"},
    "notes_create": {"action": "create"},
    "notes_append": {"action": "append"},
    "skill_save": {"action": "write"},
    "skill_reset": {"action": "delete"},
    # document_edit always edited a file into a new copy.
    "document_edit": {"mode": "edit"},
}

# The Mac tools that folded into Shell, Read and the copy tools always acted on the user's Mac,
# so a call by their old name that names no Mac still goes to it, never to the cloud computer:
# its `machineId` is `USERS_MAC`, which dispatch makes the user's one Mac or refuses.
USERS_MAC = "the user's Mac"
_ON_THE_USERS_MAC = frozenset(
    {"mac_command_run", "mac_file_read", "mac_file_to_cloud_computer", "mac_file_save"}
)

# The tool that makes the draft card for an email, Slack message or text, and its argument that
# says which.
DRAFT_EXTERNAL_MESSAGE = "DraftExternalMessage"
PLATFORM = "platform"
# Each platform's direct send, whose action (permission level, Drafts off) its draft card is.
DIRECT_SEND_ON: Mapping[str, str] = {
    "email": "SendEmail",
    "slack": "SendSlackMessage",
    "imessage": "SendIMessage",
}
# Each old send tool, with the platform DraftExternalMessage takes its calls on. One that asked
# to send now (`send_now`) goes to the direct send `OLD_TOOL_NAMES` names instead.
SPLIT_SENDS: Mapping[str, str] = {
    "email_send": "email",
    "slack_send": "slack",
    "imessage_send": "imessage",
}
_SEND_NOW = "send_now"
# The old copy onto the cloud computer, which took any file Atlas reaches, became two: a file in a
# connected drive, email or Slack (`file_id`, `message_id`) is DownloadFile's, and any other (a
# file the user sent, one Atlas made, one already on the cloud computer) CopyToCloudComputer's,
# named whole by its `from`. Its name alone is CopyToCloudComputer's.
SPLIT_COPY = "copy_to_cloud_computer"
_DOWNLOADED = ("file_id", "message_id")

# The old question tool, whose call is a SendToUser widget now: its one question with its options,
# or, when it asked several or asked for typed words, a widget SendToUser refuses saying why.
ASKED_AS_A_WIDGET = "ask_user"


def current_name(name: str) -> str:
    """The name the tool once or now called `name` has now; `name` itself when it isn't old."""
    return OLD_TOOL_NAMES.get(name, name)


def current_names(names: Iterable[str]) -> frozenset[str]:
    """`names` with each old one as its tool is named now: an old send tool as both tools its
    calls go to now."""
    return frozenset(now for name in names for now in (current_name(name), *_split_into(name)))


def _split_into(name: str) -> tuple[str, ...]:
    """The tool besides `current_name` that a call of the old `name` may go to now."""
    if name in SPLIT_SENDS:
        return (DRAFT_EXTERNAL_MESSAGE,)
    return ("DownloadFile",) if name == SPLIT_COPY else ()


def old_names(name: str) -> tuple[str, ...]:
    """The names the tool called `name` had before, sorted; none for a tool never renamed."""
    return tuple(sorted(old for old, new in OLD_TOOL_NAMES.items() if new == name))


def current_arguments(name: str, arguments: Mapping[str, Any]) -> dict[str, Any]:
    """`arguments` of a call of the tool once or now called `name` (the name the call used), each
    old argument name as the tool takes it now and with the action an old name stands for
    (`OLD_TOOL_ACTIONS`), and an old Mac tool's on the user's Mac (`USERS_MAC`) unless it named
    one; an argument given under both names keeps the value of its name now."""
    renamed = OLD_ARGUMENT_NAMES.get(current_name(name), {})
    now = {
        renamed.get(key, key): value
        for key, value in arguments.items()
        if not (key in renamed and renamed[key] in arguments)
    }
    if name in _ON_THE_USERS_MAC and not _names_a_machine(now.get("machineId")):
        now["machineId"] = USERS_MAC
    return {**now, **OLD_TOOL_ACTIONS.get(name, {})}


def _names_a_machine(value: object) -> bool:
    """Whether a `machineId` names a computer, as the tools read it (`arguments.text`): text that
    isn't blank. Anything else would take the call to the cloud computer."""
    return isinstance(value, str) and bool(value.strip())


def current_tool_call(name: str, arguments: Mapping[str, Any]) -> tuple[str, dict[str, Any]]:
    """A call of the tool once or now called `name` (the name the call used), as the tool it goes
    to now takes it: old argument names renamed and the action an old name stands for added
    (`current_arguments`). An old send tool's call goes to its direct send when it asked to send
    now (`send_now`), else to DraftExternalMessage on its platform: the call decides, as the name
    alone can't. So does an old copy's: DownloadFile for a file in a connected app, else
    CopyToCloudComputer with the file as its `from` (`SPLIT_COPY`)."""
    if name == SPLIT_COPY:
        given = dict(arguments)
        if any(given.get(key) for key in _DOWNLOADED):
            return "DownloadFile", given
        return current_name(name), {"from": given}
    if name == ASKED_AS_A_WIDGET:
        return current_name(name), _as_a_widget(arguments)
    if name not in SPLIT_SENDS:
        return current_name(name), current_arguments(name, arguments)
    given = {key: value for key, value in arguments.items() if key != _SEND_NOW}
    if arguments.get(_SEND_NOW) is True:
        return current_name(name), current_arguments(name, given)
    drafted = current_arguments(DRAFT_EXTERNAL_MESSAGE, given)
    return DRAFT_EXTERNAL_MESSAGE, {PLATFORM: SPLIT_SENDS[name], **drafted}


def _as_a_widget(arguments: Mapping[str, Any]) -> dict[str, Any]:
    """An old question call's arguments as a SendToUser widget's: its one question's words and
    options (a destructive one styled danger). Several questions, or none with options, stay as
    they were asked, which SendToUser refuses."""
    asked = arguments.get("questions")
    listed = cast(list[object], asked) if isinstance(asked, list) else []
    question = (
        cast(dict[str, Any], listed[0]) if len(listed) == 1 and isinstance(listed[0], dict) else {}
    )
    options = question.get("options")
    if not isinstance(options, list) or not options:
        return {"type": "widget", "questions": asked}
    danger = question.get("danger")
    return {
        "type": "widget",
        "widget": {
            "prompt": question.get("question"),
            "options": [
                {"label": option, **({"style": "danger"} if option == danger else {})}
                for option in cast(list[object], options)
            ],
            "multiSelect": question.get("multi_select") is True,
        },
    }


def current_call(name: str, arguments: str) -> tuple[str, str]:
    """A call as written (its tool's name and JSON arguments) with the tool and its arguments
    named as they are now; `arguments` unchanged, byte for byte, when no name in it is old."""
    now = current_name(name)
    renamed = OLD_ARGUMENT_NAMES.get(now, {})
    implied = (
        name in OLD_TOOL_ACTIONS
        or name in SPLIT_SENDS
        or name in _ON_THE_USERS_MAC
        or name in (ASKED_AS_A_WIDGET, SPLIT_COPY)
    )
    if not renamed and not implied:
        return now, arguments
    try:
        parsed: object = json.loads(arguments)
    except ValueError:
        return now, arguments
    given = cast(dict[str, Any], parsed) if isinstance(parsed, dict) else {}
    if renamed.keys().isdisjoint(given) and not implied:
        return now, arguments
    now, written = current_tool_call(name, given)
    return now, json.dumps(written, ensure_ascii=False)
