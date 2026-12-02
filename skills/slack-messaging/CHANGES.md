# What changed from the captured text

The text is Slack's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "sent via the Slack MCP tools (slack_send_message, slack_send_message_draft, slack_schedule_message)" became "sent via Atlas's Slack tools (DraftExternalMessage, slack_schedule_message)". Grok reaches Slack through Slack's own MCP server; Atlas reaches it through its Slack tools (mapping table: Slack MCP → Atlas's Slack tools). slack_send_message and slack_send_message_draft are both DraftExternalMessage, whose approval card is the draft.
- "including when using `slack_send_message`, `slack_send_message_draft`, or `slack_schedule_message`." became "including when using `DraftExternalMessage` or `slack_schedule_message`.". slack_send_message and slack_send_message_draft are both DraftExternalMessage, whose approval card is the draft (mapping table).
- "The message tools (`slack_send_message`, `slack_send_message_draft`, `slack_schedule_message`) accept" became "The message tools (`DraftExternalMessage`, `slack_schedule_message`) accept". slack_send_message and slack_send_message_draft are both DraftExternalMessage, whose approval card is the draft (mapping table).
- "messages sent through the Slack MCP message tools." became "messages sent through DraftExternalMessage.". Grok reaches Slack through Slack's own MCP server; Atlas reaches it through its Slack tools (mapping table: Slack MCP → Atlas's Slack tools). Its message tool is DraftExternalMessage.
- "rather than the MCP tools, use" became "rather than Atlas's Slack tools, use". Grok reaches Slack through Slack's own MCP server; Atlas reaches it through its Slack tools (mapping table: Slack MCP → Atlas's Slack tools).

## Can't-do lines added

- Atlas can't do this step yet: Markdown in Slack messages
- Atlas can't do this step yet: Block Kit in Slack messages
- Atlas can't do this step yet: Slack canvases
- Atlas can't do this step yet: Slack canvases
- Atlas can't do this step yet: Markdown in Slack messages
- Atlas can't do this step yet: thread replies sent to the channel
- Atlas can't do this step yet: Slack reactions
- Atlas can't do this step yet: scheduled Slack messages
- Atlas can't do this step yet: scheduled Slack messages
- Atlas can't do this step yet: Slack canvases

## Frontmatter

- `name` is the plugin's own, slack-messaging, which already starts with the app's name.
- `argument-hint` is dropped: Atlas's frontmatter is `name`, `description` and `requires_tools`, and Skill loads a skill without arguments.
