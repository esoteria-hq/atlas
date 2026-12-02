# What changed from the captured text

The text is Slack's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- "| `slack_search_public`             | Searching public channels only. Does not require user consent.                       |" — False about Atlas: SearchSlack has no public-only mode; it searches every conversation the user can read.
- "- **Private channel access.** Use `slack_search_public_and_private` when you need to include private channels, but note this requires user consent." — False about Atlas: SearchSlack already includes the private channels, DMs and group DMs the user is in, with no consent step of its own.

## Renamed beyond single names

- "with the search MCP tools (slack_search_public, slack_search_public_and_private, slack_search_channels, slack_search_users)" became "with Atlas's Slack search tools (SearchSlack, FindSlackPeopleAndChannels)". Grok reaches Slack through Slack's own MCP server; Atlas reaches it through its Slack tools (mapping table: Slack MCP → Atlas's Slack tools). SearchSlack searches every channel, DM and group DM the user can read; FindSlackPeopleAndChannels finds channels and people.
- "| `slack_search_public_and_private` | Searching all channels including private, DMs, and group DMs. Requires user consent. |" became "| `SearchSlack`                    | Searching all channels including private, DMs, and group DMs. |". slack_search_public_and_private is SearchSlack (mapping table). Its "Requires user consent." is deleted as false about Atlas: SearchSlack reads what the user's own Slack connection can read, with no consent step of its own.
- "- Use `slack_read_channel` with `oldest`/`latest` timestamps to read surrounding messages for context." became "- Use `ReadSlackConversation` with `after`/`before` times to read surrounding messages for context.". slack_read_channel is ReadSlackConversation (mapping table), whose time bounds are after and before.

## Can't-do lines added

- Atlas can't do this step yet: Slack search options
- Atlas can't do this step yet: Slack search options
- Atlas can't do this step yet: Slack channel member lists

## Frontmatter

- `name` is the plugin's own, slack-search, which already starts with the app's name.
- `argument-hint` is dropped: Atlas's frontmatter is `name`, `description` and `requires_tools`, and Skill loads a skill without arguments.
