"""What each app that tells Atlas of a change covers, product by product; this catalogue never
grants runtime authority."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ProductCapability:
    product: str
    events: tuple[str, ...]
    grants: tuple[str, ...]
    reads: tuple[str, ...]
    setup: tuple[str, ...]
    gaps: tuple[str, ...]
    verification: str
    references: tuple[str, ...] = ()


_SET_UP = "Set up as you connect, through the server's route broker; renewed before it expires"
_NATIVE = {
    "linear": {
        "Issues": (
            ("issue.create", "issue.update"),
            ("Issue read access in your Linear workspace",),
            ("ReadLinearIssue", "ReadLinearProject", "ListLinearComments"),
            "Atlas's Linear app installed in your workspace; its webhook covers every team",
            "https://linear.app/developers/webhooks",
        ),
    },
    "github": {
        "Repositories": (
            (
                "CI failing on a coding job's pull request",
                "A review or a comment on a coding job's pull request",
            ),
            ("The GitHub App installed on the Repositories you pick, with Checks read",),
            ("GitHub's MCP reads of pull requests, checks and comments", "CodingAgent get"),
            "Atlas's GitHub App installed by the Repositories' owner; set up as you connect,"
            " through the server's route broker",
            "https://docs.github.com/en/webhooks/webhook-events-and-payloads",
        ),
    },
    "google": {
        "Gmail": (
            ("New and changed mail (not spam, the bin or promotions)",),
            ("gmail.readonly or gmail.modify for conversation bodies",),
            ("ReadEmailThread", "SearchEmailThreads", "Gmail history cursor"),
            _SET_UP,
            "https://developers.google.com/workspace/gmail/api/guides/push",
        ),
        "Calendar": (
            ("Calendar event changes and cancellations", "Meeting time reached"),
            ("Read access to the calendars you own",),
            ("ListCalendarEvents", "Calendar sync token"),
            _SET_UP,
            "https://developers.google.com/workspace/calendar/api/guides/push",
        ),
        "Drive": (
            ("Changes to the files Atlas can see in your Drive",),
            (
                "In your Drive, Atlas may see only the files it made; an account connected"
                " earlier lets it read all of them",
            ),
            ("ReadConnectedFile", "SearchConnectedFiles", "Drive change page token"),
            _SET_UP,
            "https://developers.google.com/workspace/drive/api/guides/manage-changes",
        ),
    },
    "microsoft": {
        "Outlook": (
            ("Mail changes",),
            ("Mail.Read and refresh access",),
            ("ReadEmailThread", "SearchEmailThreads", "Graph mail delta link"),
            _SET_UP,
            "https://learn.microsoft.com/en-us/graph/outlook-change-notifications-overview",
        ),
        "Calendar": (
            ("Calendar event changes and cancellations", "Meeting time reached"),
            ("Calendars.Read",),
            ("ListCalendarEvents", "Graph calendar delta"),
            _SET_UP,
            "https://learn.microsoft.com/en-us/graph/outlook-change-notifications-overview",
        ),
        "OneDrive": (
            ("Changes in your OneDrive",),
            ("Files.Read.All",),
            ("ReadConnectedFile", "Graph drive delta link"),
            _SET_UP,
            "https://learn.microsoft.com/en-us/graph/change-notifications-overview",
        ),
        "SharePoint": (
            ("Changes in your OneDrive for work, which SharePoint holds",),
            ("Files.Read.All",),
            ("ReadConnectedFile",),
            _SET_UP,
            "https://learn.microsoft.com/en-us/graph/change-notifications-overview",
        ),
        "Teams": (
            ("Messages in your most recent chats", "Channel messages, with your admin's consent"),
            ("Chat.Read; ChannelMessage.Read.All only with tenant admin consent",),
            ("SearchMicrosoftMethods", "RunMicrosoftMethod: permitted Teams reads"),
            _SET_UP,
            "https://learn.microsoft.com/en-us/graph/teams-changenotifications-chatmessage",
        ),
    },
    "slack": {
        "Messages": (
            ("Messages in your DMs and the channels you're in", "Message edits and deletions"),
            ("History scopes for those conversations",),
            ("ReadSlackConversation", "SearchSlack"),
            _SET_UP + "; joining or leaving a conversation updates it",
            "https://docs.slack.dev/apis/events-api/",
        ),
    },
}
_READS = {
    "apple_notes": ("MacReadNotes",),
    "imessage": (
        "ReadIMessageActivity",
        "ListIMessageConversations",
        "SearchIMessages",
        "ReadIMessageConversation",
    ),
    "mac_files": ("SearchComputerFiles", "Read"),
    "obsidian": ("SearchObsidian", "ReadObsidianNote"),
}


def products(
    provider: str, transport: str, names: tuple[str, ...]
) -> tuple[ProductCapability, ...]:
    """What each product of an app that tells Atlas of a change covers; any other app tells Atlas
    nothing, and Atlas reads it while it works."""
    if provider == "custom_mcp":
        return (
            ProductCapability(
                "Custom MCP",
                (),
                ("Selected tools and the task's existing scope",),
                ("SearchAppActions", "RunAppAction: established selected reads"),
                ("Add a hosted URL and select tools in Connectors.",),
                ("No background monitoring, observers or automatic source coverage is installed.",),
                "on_demand",
            ),
        )
    result: list[ProductCapability] = []
    for name in names or (provider,):
        definition = _NATIVE.get(provider, {}).get(name)
        if definition:
            events, grants, reads, setup, reference = definition
            result.append(
                ProductCapability(
                    name,
                    events,
                    grants,
                    reads,
                    (setup,),
                    ("Source health says whether it is set up and telling Atlas now.",),
                    "documented",
                    (reference,),
                )
            )
        else:
            result.append(
                ProductCapability(
                    name,
                    (),
                    ("Current read permission",),
                    _READS.get(provider, ("GetDynamicTools", "Verified provider read actions")),
                    ("Nothing to set up.",),
                    ("This app doesn't tell Atlas of changes; Atlas reads it while it works.",),
                    "on_demand" if transport == "none" else "unverified",
                )
            )
    return tuple(result)
