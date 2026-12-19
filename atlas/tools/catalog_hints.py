"""The one-line hints a chat's <dynamic_tool_catalog> gives the tools that need one: what the tool
is for and the mistake to avoid, so the model can pick among names it hasn't looked up."""

ATLAS_TOOLS_FIRST = (
    "Atlas's own tools, listed first: they are trusted and core to your job, so prefer one over "
    "a connector that covers the same need. Read a tool's schema with GetDynamicTools, then call "
    "it with CallDynamicTool."
)

_SEE_IT_FIRST = "For a message the user should see first, use DraftExternalMessage."

CATALOG_HINTS: dict[str, str] = {
    "AskToConnect": (
        "Search the connector catalog and ask the user to connect an app a requested deliverable "
        "needs, without asking first: its Connect card is the ask, never an offer in words. "
        "Deliver what you can without it first."
    ),
    "CheckSubagent": (
        "See a running Subagent's status and recent steps. For diagnosing, not polling."
    ),
    "MessageSubagent": "Send a new instruction into a running Subagent without stopping it.",
    "StopSubagent": (
        "Stop one Subagent, or every one with all: true. The first call for any request to stop."
    ),
    "FindRolodexRoutes": "Find who could introduce the user to a person or company.",
    "LeaveRolodexNote": (
        "Leave what you learned about a person or company for the next Rolodex reading, only when "
        "this run can't change pages. The user's chat changes them with UpdateRolodex."
    ),
    "ProposeRuleChange": (
        "Offer one change to the user's Auto Review rules on a card, or read the rules. Not for a "
        "one-off."
    ),
    "UpdateBriefNotes": "Keep a lasting change to one of the built-in briefs as a note on it.",
    "UpdateSkill": (
        "Save, rewrite or delete one of the user's own skills, only when they ask. Load "
        "skill-authoring first."
    ),
    "RequestUserForm": (
        "Ask the user for a password, code or card number in the Secure Form: it goes straight "
        "into the page and you never see it."
    ),
    "SearchPastChats": "Search earlier chats, Compose drafts, jobs and events by words.",
    "SearchAtlasDocs": (
        "Check Atlas's built-in capabilities, connectors, live connection status, UI map, and "
        "guides before telling the user Atlas cannot do something."
    ),
    "ReadTranscript": "Read one earlier session in full, after SearchPastChats finds it.",
    "ReadTrail": (
        "Read What Atlas did over a period: what went out, to whom and on whose say-so, before "
        "saying what Atlas sent or did."
    ),
    "SearchGlances": (
        "Search what the user looked at on screen (pages, chats, any app) by words, day and app."
    ),
    "ReadGlance": "Read one Glance whole, after SearchGlances finds it.",
    "TodoWrite": (
        "The queue of what the user asked for in this task. What they have going on beyond it "
        "stays in Open items."
    ),
    "SetConnectorInstructions": "Save how the user wants a connector used, or clear it.",
    "UpdateStandingChecks": (
        "HEARTBEAT.md, the user's standing checks: add a watch with no end at their word, or read "
        "or remove one. Every round runs them."
    ),
    "UpdateLessons": (
        "LESSONS.md, what Atlas noticed from what the user did with its cards: read it, or remove "
        "or correct a line at the user's word."
    ),
    "ReadReferences": (
        "List saved user references (links, uploaded files, pasted notes) or inspect one in full."
    ),
    "UpdateReference": (
        "Add or remove a durable user reference (link, text, or file) under What Atlas knows when "
        "the user asks directly."
    ),
    "SetWritingFirst": (
        "Change, read or take back when and how often you write to the user first, and how much "
        'you bring them (the level), as soon as they say so, an aside such as "you check in too '
        'much" or "not before 9am" included. "be quieter", "bring me less", "you\'re bringing me '
        'too much" and "be more proactive" are the level, never a Preference.'
    ),
    "PublishFile": "Keep a finished file as a downloadable result.",
    "ShareFile": (
        "Share a file Atlas made with named people or by link, only when the user asked. The share "
        "waits on its card."
    ),
    "AwaitShell": "Wait for a background Shell job, or sleep. Never sleep in Shell.",
    "CopyToCloudComputer": "Copy a file from the user's computer onto your cloud computer.",
    "DownloadFile": (
        "Fetch a Drive, OneDrive, SharePoint, email or Slack file onto your cloud computer. Not "
        "for URLs (WebFetch)."
    ),
    "ListMachines": "List the user's computers and the machineId for Shell, Read and file copies.",
    "FetchConnectedActivity": (
        "Read how the user uses their Claude Code or Codex (connectors, plugins, skills, recent "
        "prompts) after one card, when they ask: the only way into ~/.claude and ~/.codex."
    ),
    "CopyFromCloudComputer": "Copy a file from your cloud computer onto the user's computer.",
    "SendIMessage": (
        "Sends a text as the user now, with no draft card. Only when they explicitly asked for "
        "that send."
    ),
    "SendEmail": (
        f"Sends now as the user, with no draft card, and can't be recalled. {_SEE_IT_FIRST}"
    ),
    "SaveEmailDraft": (
        "Saves an email or reply to the user's own mailbox drafts without sending. Use for "
        "draft-only requests; use DraftExternalMessage for a send-approval card."
    ),
    "EditCrmRecord": "Make a requested reversible change to a record in the user's CRM.",
    "RunAppAction": (
        "Run an action in a connected app found with SearchAppActions. Read its input_schema first."
    ),
    "UploadFile": "Put a file into the user's Google Drive or OneDrive and give its link.",
    "SendSlackMessage": (f"Posts now as the user, with no draft card. {_SEE_IT_FIRST}"),
    "RequestCardPurchase": (
        "Pay at a filled checkout with the user's Ramp or Link card; never type a card. Load "
        "purchases first."
    ),
}
