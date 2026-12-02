# What changed from the captured text

The text is Grok Bot's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- "For email, from is the chosen account's real sending address as a plain email address, shown on the card's From row. For Gmail, omit from: Sand fills in the account's default address, the only one Gmail can send from, so never offer an alias or a noreply. For Outlook, from is required: get_me returns it in the mail field, and an Outlook draft also sets mailbox to outlook." — False about Atlas: DraftExternalMessage and SaveEmailDraft take the sending account as `account` (as SearchEmailThreads labels it); they have no from or mailbox field and there is no get_me.
- ", or for a message that must carry a file attachment, which the card cannot" — False about Atlas: DraftExternalMessage attaches files to the card's email.
- " and any inbox of your own" — DraftExternalMessage sends from a connected mail account; Atlas has no inbox of its own for a one-off email.

## Renamed beyond single names

- "When DraftExternalMessage is among your tools:" became "When DraftExternalMessage is among your tools:". Grok's DraftExternalMessage card is Atlas's send review card: DraftExternalMessage for an email, DraftExternalMessage for a Slack message.
- "DraftExternalMessage is how every email or Slack message goes out under the user's name." became "DraftExternalMessage (platform email, or slack for Slack) is how every email or Slack message goes out under the user's name.". Grok's DraftExternalMessage card is Atlas's send review card: DraftExternalMessage for an email, DraftExternalMessage for a Slack message.
- "providerIdentifier exactly as GetMcpServerStatus lists it for the account you mean," became "the account exactly as SearchEmailThreads labels it for the account you mean,". Atlas's DraftExternalMessage names the sending account as `account`, as SearchEmailThreads labels it; Grok's providerIdentifier came from GetMcpServerStatus.
- "means a DraftExternalMessage card, not a Gmail or Outlook draft." became "means an DraftExternalMessage card, not a Gmail or Outlook draft.". Grok's DraftExternalMessage card is Atlas's send review card: DraftExternalMessage for an email, DraftExternalMessage for a Slack message.
- "Call a connector's create_draft only to save a draft they asked to keep in their mailbox" became "Call SaveEmailDraft only to save a draft they asked to keep in their mailbox". Atlas saves a mailbox draft with SaveEmailDraft, not a connector's create_draft.
- "call that Gmail or Outlook connector's create_draft, with replyToMessageId for a reply," became "call SaveEmailDraft with that Gmail or Outlook account, with thread_id for a reply,". Atlas saves a mailbox draft with SaveEmailDraft, which takes the account and a reply's thread_id.

## Can't-do lines added

None.

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured catalog line, renamed by the table.
- "Other apps: an iMessage goes through DraftExternalMessage; a message on a website, such as LinkedIn, goes to a computerUse Subagent, which proposes its send button with ProposeElementClick; its card waits in the chat." — Atlas's routes for a message outside email and Slack. The audit's "which only a click approves" is left out: approvals follow Grok Bot's (docs/adr/2026-10-29-approvals-follow-grok-bot-above-a-code-floor.md).

## Replaced

- "offer to read a few recent messages in that specific channel, DM, or thread first" → "read their style with GetUserVoice and a few recent messages in that specific channel, DM, or thread first" — Reading is ordinary work the request authorizes, and Atlas keeps the user's learned style in GetUserVoice.
- "and for Slack the real channel or DM conversation id from the connector's search tools, never guessed." → "and for Slack the channel, the people or the message link DraftExternalMessage takes, found with FindSlackPeopleAndChannels or SearchSlack, never guessed." — DraftExternalMessage takes a channel, people or a message link (atlas/tools/slack_send.py).
- "Send on the card really sends the email through the chosen Gmail or Outlook connector. If a new message's send fails, nothing goes out and the card is editable again for the user to retry. The rare exception is a reply whose finishing send fails after the reply was staged as a draft in that mailbox. Your resume summary will say the message was staged but NOT sent; report that truthfully and never call it sent." → "Send on the card really sends the email through the chosen Gmail or Outlook account. Report the outcome the card reports; when delivery is uncertain, Atlas checks before anything is sent again, so never call it sent until it says so." — Atlas reports the provider's actual outcome and pauses an uncertain delivery to check it (atlas/tools/email_send.py); the staged-draft path was the source product's.
