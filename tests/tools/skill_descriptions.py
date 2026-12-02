"""Real bundled skills' descriptions, as the skill list reads them (whitespace made single spaces),
for the tests of how an over-budget list cuts one."""

AUTOMATION_BUILDER = (
    "Design, troubleshoot, and optimize marketing automations. Use when the user wants to build "
    "workflows, set up triggers, create drip sequences, or debug why an automation isn't working."
)
STATUS_REPORT = (
    "Generate project status reports from Jira issues and publish to Confluence. When an agent "
    "needs to: (1) Create a status report for a project, (2) Summarize project progress or "
    "updates, (3) Generate weekly/daily reports from Jira, (4) Publish status summaries to "
    "Confluence, or (5) Analyze project blockers and completion. Queries Jira issues, categorizes "
    "by status/priority, and creates formatted reports for delivery managers and executives."
)
MEETING_PREP = (
    "Prepare for an upcoming meeting — surface context from past meetings, related docs, and "
    'attendee information. Trigger phrases include "prep for my meeting", "context for the '
    'meeting", "what should I know before", "1:1 prep with", "prepare for [name]", "background '
    'on this meeting", "agenda context", "talking points for".'
)
KNOWLEDGE_CAPTURE = (
    "Transform conversations and discussions into structured documentation pages in Notion. "
    "Captures insights, decisions, and knowledge from chat context with proper organization and "
    "linking."
)
PROTO_CODEBASE = (
    'When the user wants Atlas to learn their app before prototyping in it ("learn our '
    'codebase", "map our components and screens"), after a repository change, or when the UI map '
    "is over 14 days old or a prototype build trips on it, read this: it reads the repository and "
    "the running app into a short UI map that every brief starts from. Building the prototype is "
    "proto-build's."
)
EXA_FETCH = (
    "Read a webpage's full content using Exa. Gets clean markdown text from any URL. Use when you "
    "have a specific URL and need its contents. Supports batching multiple URLs. Use "
    "exa-web-search instead when you need to find pages first."
)
CONFERENCE_CALLS = (
    "Build multi-party calls using Twilio Conference. Covers warm transfer, cold transfer, "
    "coaching (whisper), hold vs mute, participant modes, and supervisor barge. Use this skill for "
    "any contact center, support line, or scenario requiring transfers, holds, or multi-party "
    "calls."
)

# The skills these descriptions are bundled with, by name.
BY_NAME = {
    "activecampaign-automation-builder": AUTOMATION_BUILDER,
    "atlassian-generate-status-report": STATUS_REPORT,
    "glean-meeting-prep": MEETING_PREP,
    "notion-knowledge-capture": KNOWLEDGE_CAPTURE,
    "proto-codebase": PROTO_CODEBASE,
    "exa-fetch": EXA_FETCH,
    "twilio-conference-calls": CONFERENCE_CALLS,
}
