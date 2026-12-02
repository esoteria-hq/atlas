"""Each connected account's actions, the rows its Connectors page lists with their permission level
(GLOSSARY: Permission level), and which of them a tool call is. An action is an operation Atlas's
code already sorts by effect, not a tool: the tools that work through a connection's kind of work
(each declares its row where it registers, `register(row=...)`), an app's own actions
(`AppActions`, sorted by `how_it_runs`), and a custom or hosted MCP server's tools. Which account
and action a call is, its tool's target finds (`register(target=...)`, `call_targets`)."""

import re

from atlas.apps import App
from atlas.connections import app_actions
from atlas.connections.reach import Reach, Using, reach_by_id
from atlas.connector_action_words import Effect
from atlas.integrations.errors import ProviderError
from atlas.sales_apps import every_app
from atlas.store import custom_mcp as saved_mcp
from atlas.tools.app_rules import Runs, how_it_runs
from atlas.tools.call_targets import NAMED_ACCOUNT, CallAction, ConnectorAction, tool_action
from atlas.tools.registry import (
    Account,
    JsonObject,
    ToolContext,
    needs_of,
    row_of,
    target_of,
    tools_where,
)

# How an app's action runs, as the effect its row shows; one it never runs has no row.
_RUNS_AS: dict[Runs, Effect | None] = {
    "reads": "reads",
    "changes": "changes",
    "spends_credits": "spends",
    "launches": "sends",
    "never": None,
}

# The longest vendor words a row label takes; longer ones label it by its id.
_LABEL_CHARS = 60

# The order Atlas's own rows read on an account's page, by their tools' names: each kind of work in
# turn, its reads first. A row not named here comes after them, by its tool's name.
_PAGE_ORDER = (
    # Email
    "SearchEmailThreads",
    "ReadEmailThread",
    "EnterSignInCode",
    "SaveEmailDraft",
    "SendEmail",
    # Calendar
    "ListCalendarEvents",
    "FindFreeTime",
    "EditCalendarEvent",
    # Files and contacts
    "SearchConnectedFiles",
    "ReadConnectedFile",
    "UploadFile",
    "FindContacts",
    # Google and Microsoft requests beyond the rows above
    "RunGoogleMethod",
    "RunMicrosoftMethod",
    # Slack
    "FindSlackPeopleAndChannels",
    "ReadSlackConversation",
    "SearchSlack",
    "SendSlackMessage",
    "EditSlackMessage",
    "DeleteSlackMessage",
    "ReactToSlackMessage",
    "SetSlackStatus",
    # CRMs
    "EditCrmRecord",
    # People finders
    "FindApolloProspects",
    "FindApolloEmails",
    "RunClayResearch",
    # Instantly
    "RunInstantlyMethod",
    "ListInstantlyCampaigns",
    "ListInstantlyReplies",
    "CreateInstantlyCampaign",
    "LaunchInstantlyCampaign",
    # Notion
    "SearchNotion",
    "ReadNotionPage",
    "ListNotionBlocks",
    "FindNotionRows",
    "CreateNotionPage",
    "AppendNotionPage",
    "EditNotionPage",
    # Linear
    "SearchLinear",
    "ReadLinearIssue",
    "ReadLinearProject",
    "ListLinearComments",
    "CreateLinearIssue",
    "EditLinearIssue",
    "CreateLinearProject",
    "EditLinearProject",
    "CreateLinearComment",
    # Figma
    "ReadFigmaFile",
    "ListFigmaFileItems",
    "DownloadFigmaNode",
    "CreateFigmaComment",
    # GitHub
    "ListGitHubRepositories",
    "CloneGitHubRepository",
    "PublishGitHubBranch",
    # Finance
    "ListFinanceActions",
    "RunFinanceRead",
    "ProposeFinanceChange",
    "RequestCardPurchase",
    # Messaging apps' events
    "ListMessagingEvents",
    # Public research
    "ReadLinkedInProfile",
    "ReadLinkedInCompany",
    "ListLinkedInCompanyPosts",
    "SearchReddit",
    "ReadRedditPost",
    "ListSubredditPosts",
    "SearchTikTok",
    "ReadTikTokVideo",
    "ReadTikTokProfile",
    "ListTikTokVideos",
    "ListTikTokComments",
    "ReadTikTokTranscript",
    "SearchX",
    "ReadXPost",
    "ReadXThread",
    "ListXUserPosts",
    "SearchXquik",
    "ReadXquikPost",
    "ReadXquikThread",
    "ListXquikUserPosts",
    "SearchYouTube",
    "ReadYouTubeItem",
    "ListYouTubePlaylistVideos",
    "ListYouTubeComments",
    "ReadYouTubeTranscript",
)


async def actions_of(using: Using, connection_id: str) -> list[ConnectorAction]:
    """The account's actions in the order its page lists them: Atlas's own tools for each kind of
    work it does, then its app's actions or its MCP server's tools. Empty for a connection gone
    or one whose provider this server lacks; an app that doesn't answer lists only Atlas's."""
    try:
        mcp = saved_mcp.get(using.database, connection_id)
    except ValueError:
        mcp = None
    if mcp is not None:
        return [_mcp_action(tool) for tool in mcp.tools]
    reach = reach_by_id(using, connection_id)
    if reach is None:
        return []
    listed = [action for name in _rows() if (action := _tool_action(name, reach))]
    app = _app_of(reach)
    if app is None or not reach.does("apps"):
        return listed
    try:
        offered = await app_actions.actions(reach)
    except (ProviderError, OSError, ValueError):
        return listed
    return listed + [a for offer in offered if (a := app_action(app, offer.id, offer.about))]


async def call_actions(
    name: str, parsed: JsonObject, context: ToolContext
) -> list[CallAction] | str:
    """The accounts whose action this call uses, as its tool's target finds them (`target_of`;
    the account its arguments name for a tool with a row that declares none): a read every
    candidate, so Off can exclude each independently; a call that acts, its one account. A
    failed search returns its own refusal before a handler can retry it."""
    target = target_of(name) or (NAMED_ACCOUNT if row_of(name) is not None else None)
    return await target.calls(name, parsed, context) if target else []


def _rows() -> list[str]:
    """Every tool with a row on its account's page, in the page's order (`_PAGE_ORDER`)."""
    ranked = {name: rank for rank, name in enumerate(_PAGE_ORDER)}
    return sorted(
        tools_where(lambda tool: tool.row is not None),
        key=lambda name: (ranked.get(name, len(ranked)), name),
    )


def _tool_action(name: str, reach: Reach) -> ConnectorAction | None:
    needs = needs_of(name)
    if not isinstance(needs, Account):
        return None
    if needs.provider is not None and needs.provider != reach.connection.provider:
        return None
    if needs.kind is not None and not reach.does(needs.kind):
        return None
    return tool_action(name)


def _app_of(reach: Reach) -> App | None:
    return next((app for app in every_app() if app.id == reach.connection.provider), None)


def app_action(app: App, action: str, about: str) -> ConnectorAction | None:
    """The row of `app`'s own action `action` (`about`, the app's words for it), with the effect
    it runs as; None for one Atlas never runs."""
    effect = _RUNS_AS[how_it_runs(app, action)]
    if effect == "changes" and action in app.seen_by_others:
        effect = "sends"
    return ConnectorAction(action, _said(action, about), effect, about=about) if effect else None


def _mcp_action(tool: JsonObject) -> ConnectorAction:
    """An MCP tool's effect is read from each call's own arguments, so every row has its level."""
    name = str(tool["name"])
    about = str(tool.get("description", ""))
    return ConnectorAction(name, _said(name, ""), "changes", about=about)


def _said(action: str, about: str) -> str:
    """An action's row label: the vendor's first words for it, else its id as words
    ("create_person" and "createPerson" read "Create person"); a catalogue method's family first
    ("Crm products: List"), since its words alone repeat across families."""
    family, _, method = action.rpartition("__")
    first = re.split(r"(?<=[.!?])\s", about.strip(), maxsplit=1)[0].rstrip(".")
    said = first if 0 < len(first) <= _LABEL_CHARS else _as_words(method)
    return f"{_as_words(family)}: {said}" if family else said


def _as_words(name: str) -> str:
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name)
    words = " ".join(re.findall(r"[A-Za-z0-9]+", spaced)).lower()
    return words[:1].upper() + words[1:] if words else name
