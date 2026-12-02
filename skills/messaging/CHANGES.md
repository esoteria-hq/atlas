# What changed from the captured text

The text is Muse's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- "Muse's own chats on messaging services are different. A direct side chat on WhatsApp, Telegram or Messenger reaches only the user, and in a group chat Muse speaks as itself. To have Muse post in a group it belongs to, give that group's worker the task with `chat.send_message`. Read `~/docs/chat-connections.md` for these chats." — Atlas has no chats of its own on WhatsApp, Telegram or Messenger: the user talks to Atlas in its app, and a message on those services goes out from the user's own account.
- "Replies to what the user sends from a side chat return there automatically. Never aim `chat.send_message` or a scheduled job at a direct side chat from another chat. A scheduled job delivers there only when it was created in that same chat." — Atlas has no chats of its own on WhatsApp, Telegram or Messenger: the user talks to Atlas in its app, and a message on those services goes out from the user's own account.
- "and for Muse's calls to businesses" — Atlas places no phone calls ("phone calls" is a missing capability).
- "On glasses, follow [Calls and Texts from Glasses](/opt/muse/skills/wearables-comms/SKILL.md)." — Atlas runs on no glasses or wearables.
- "- [Slack](https://app.slack.com/) only to share a file, which the Slack connector cannot upload." — In SKILL.md: False: DraftExternalMessage shares any file Atlas can reach with the words (audit-muse messaging 7).

## Renamed beyond single names

- Each link to a Muse connector doc, `[<App>](/opt/hatch/connectors/<app>/CONNECTOR.md)`, became "<App> (the using-<app> skill)", naming Atlas's connector guide for that app (mapping table: CONNECTOR.md links → the using-<app> guide), or that guide marked (missing) where Atlas has no connector for the app.
- Each link to another Muse skill, `[<Title>](/opt/muse/skills/<name>/SKILL.md)`, became "the <name> skill", marked (missing) where Atlas doesn't bundle that skill (spec, Copying rules).
- "Read `~/docs/calls-texts-notifications.md` for that." became "Read `~/docs/calls-texts-notifications.md` (missing) for that.". Muse's manual was never captured, so it is marked missing.

## Can't-do lines added

- Atlas can't do this step yet: phone calls
- Atlas can't do this step yet: personal WhatsApp sends (SKILL.md)

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured skill.yaml description, renamed by the table; Muse's `include_in_prompt` and other skill.yaml fields are dropped. It was rewritten later; Replaced gives it as it is now.

## Replaced

- "- Texting from the user's own phone number needs a paired phone or Mac that advertises a send command. Read `~/docs/calls-texts-notifications.md` (missing) for that." → "- Text from the user's own number with `DraftExternalMessage` (their Messages on their Mac, iMessage or SMS); read the conversation first with `SearchIMessages` and `ReadIMessageConversation`." — In SKILL.md: Atlas has this: DraftExternalMessage texts from the user's Messages on their Mac (audit-muse messaging 1).
- "- Capture the conversation's current position before sending, then use the connector's follow-up mechanism so a quick reply is not missed." → "- Capture the conversation's current position before sending, then keep the exchange as an Open item waiting on them so a quick reply is not missed: a Slack, Gmail, Outlook or Teams reply wakes Atlas, and for another channel give the item a check-again time." — In SKILL.md: Atlas follows a reply with an Open item waiting on the person; only some apps wake Atlas on a change (prompt_text.py) (audit-muse messaging 3).
- "- Automatic and recurring sends depend on the connector, and several allow none. Where a connector cannot send unattended, prepare drafts for the user to approve one at a time." → "- Automatic and recurring sends depend on the send tool: `DraftExternalMessage` each wait for the user's approval today, so prepare drafts for the user to approve one at a time." — In SKILL.md: Atlas's send tools each wait for the user's approval (their tool descriptions); under the developer's approvals decision the line describes the tools rather than a card rule (audit-muse messaging 4).
- "If nothing here fits, look on the web for a maintained API or MCP server and set it up with the `custom-connector-setup` skill, or build a custom connector." → "If nothing here fits, offer an app on the Connectors page with `AskToConnect`; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill)." — In SKILL.md: Atlas can't set up or build a connector from the chat; an app is connected on the Connectors page (AskToConnect) and a hosted MCP server is added there under Custom MCP connections (audit-muse X1).
- "- WhatsApp (the `using-whatsapp` skill (missing)) for the user's personal WhatsApp chats, scheduled texts and reply follow-through." → "- WhatsApp: read the user's chats on their Mac with `Shell` (with the Mac's machineId) (read-only). A WhatsApp Business number uses the `using-whatsapp-business` skill. Atlas can't do this step yet: personal WhatsApp sends - Send from the user's personal WhatsApp, with scheduled texts and reply follow-through." — In SKILL.md: Atlas reads personal WhatsApp on the Mac with Shell (with the Mac's machineId) and has a WhatsApp Business connector, but can't send from personal WhatsApp (audit-muse messaging 5).
- "- [Microsoft Teams](https://teams.microsoft.com/) for work chats in organizations that use Teams." → "- Microsoft Teams (the `using-microsoft` skill, through `SearchMicrosoftMethods`) for chats and channel messages in organizations that use Teams." — In SKILL.md: SearchMicrosoftMethods covers Teams chats and channel messages (audit-muse messaging 6).

## Replaced

- "Message other people from the user's own accounts, such as WhatsApp, Messenger or Slack, and carry a delegated conversation through to its result." → "When the user asks you to text, message or reply to someone on Slack, Teams, iMessage, WhatsApp or another chat app, or to carry a conversation for them until it gets an answer, read this before you write or send anything. Email is email-management; the draft card and the user's voice are send-on-behalf." — The description now says when to load the skill, in the words a user asks with (skill picking, 2026-11-05).

## Browser steps go to a computerUse Subagent

- Since 1 Nov Atlas's chat never clicks, types or scrolls in the browser: it sends every browser step to a computerUse Subagent with Task (atlas/harness/delegating_prompt.py, the Screen rule), and only that Subagent holds ProposeElementClick (atlas/tools/offered_toolsets.py). When this skill was first imported, Muse's `browser.browse` was renamed to "your own browser tools" and the task's steps became the agent's own; the mapping table now renames it "a computerUse Subagent through Task", so Muse's line is copied as captured with that rename, and the entries that made its steps the agent's own are gone.
