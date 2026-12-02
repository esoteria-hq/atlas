# What changed from the captured text

The text is Muse's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- ""Your inbox", "your email", "Muse Mail", the assistant's name followed by "mail" and mail forwarded to the assistant mean Muse Mail, Muse's own mailbox, which is never the user's account." — Atlas has no mailbox of its own that receives the user's mail ("an inbox of Atlas's own" is a missing capability), so "your inbox" never means one and a send never falls back to one; the developer decided this deletion.
- "Muse Mail when it is set up and" — Atlas has no mailbox of its own that receives mail ("an inbox of Atlas's own" is a missing capability), so there is no such inbox to check; the rest of the step holds.
- "Muse Mail as well as" — Atlas has no mailbox of its own that receives mail ("an inbox of Atlas's own" is a missing capability), so there is no such inbox to check; the rest of the step holds.
- "unless they chose Muse Mail" — Atlas has no mailbox of its own that receives the user's mail ("an inbox of Atlas's own" is a missing capability), so "your inbox" never means one and a send never falls back to one; the developer decided this deletion.
- "They differ, because Gmail and Outlook need the exact message shown to the user first while Muse Mail relies on its own approval card." — Every email Atlas sends goes on a review card showing the exact message, whichever account sends it, and Atlas has no mailbox of its own; the connectors' rules don't differ that way.

## Renamed beyond single names

- Each link to a Muse connector doc, `[<App>](/opt/hatch/connectors/<app>/CONNECTOR.md)`, became "<App> (the using-<app> skill)", naming Atlas's connector guide for that app (mapping table: CONNECTOR.md links → the using-<app> guide), or that guide marked (missing) where Atlas has no connector for the app.
- Each link to another Muse skill, `[<Title>](/opt/muse/skills/<name>/SKILL.md)`, became "the <name> skill", marked (missing) where Atlas doesn't bundle that skill (spec, Copying rules).
- "Use Muse Mail when no account of theirs is connected, and ask which account" became "Ask which account". Deletes "Use Muse Mail when no account of theirs is connected, and" (Atlas has no mailbox of its own to fall back to; the developer decided this deletion) and capitalises the next word.
- "through `browser.browse`" became "with a computerUse Subagent through Task". Mapping table: browser.browse → a computerUse Subagent through Task, with "with" so the sentence reads.

## Can't-do lines added

- Atlas can't do this step yet: an inbox of Atlas's own
- Atlas can't do this step yet: revising a saved draft (SKILL.md)
- Atlas can't do this step yet: unsubscribing from mail (SKILL.md)

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured skill.yaml description, renamed by the table; Muse's `include_in_prompt` and other skill.yaml fields are dropped. It was rewritten later; Replaced gives it as it is now.
- "An email to many people is a click-only card: the user must click it, and a spoken approve won't send it." — In SKILL.md: Sends to many people are click-only cards (the repository's approval invariant; docs/adr/2026-10-13-a-spoken-approve-sends-everyday-cards-only.md), and they stay on the floor in docs/adr/2026-10-29-approvals-follow-grok-bot-above-a-code-floor.md (audit-muse email-management 9).

## Replaced

- "- When the user wants a draft, save a real draft in their mail app if its connector supports drafts, and revise that same draft as they change it." → "- When the user wants a draft ("draft an email to …"), it is a DraftExternalMessage card, as the `send-on-behalf` skill says. Save a real draft in their mail app with `SaveEmailDraft` only when they ask to keep it in their mailbox ("leave it in my Gmail drafts"). A reply saved again on the same thread revises the draft Atlas left there, unless the user changed it since. Atlas can't do this step yet: revising a saved draft - Revise any other saved draft in place as the user changes it, rather than saving a new one beside it." — In SKILL.md: SaveEmailDraft saves a draft, and on a thread where Atlas saved one it updates that draft while the user hasn't changed it, as the engine's tools guide says for SaveEmailDraft; revising any other draft in place is a gap (audit-muse email-management 3; 'revising a saved draft' in the fixed list). A draft the user asks for is a DraftExternalMessage card and a mailbox draft only when they ask to keep one there, Grok Bot's send-on-behalf way, by the developer's decision 4 (issue 64): "draft an email" loaded both this skill and send-on-behalf, which disagreed.
- "- Before sending, follow the sending connector's confirmation and approval rules exactly." → "- Send with `DraftExternalMessage`, Atlas's send tool for both Gmail and Outlook, and follow its confirmation and approval rules exactly." — In SKILL.md: Atlas has one send tool for every connected mailbox; under the developer's approvals decision the line names the tool and its rules rather than a card (audit-muse email-management 4).
- "before archiving, trashing or labeling them" → "before archiving or labeling them" — In SKILL.md: Atlas never trashes or deletes mail: RunGoogleMethod refuses TRASH labels and delete methods (atlas/integrations/google_catalogue.py) (audit-muse email-management 2).
- "- Prefer what can be undone. Archive or trash instead of deleting permanently, and unsubscribe only through the connector's own unsubscribe operation." → "- Prefer what can be undone. Archive or label instead: Atlas never trashes or deletes mail, so name the messages the user may want to delete themselves. Atlas can't do this step yet: unsubscribing from mail - Unsubscribe only through the connector's own unsubscribe operation." — In SKILL.md: Atlas never trashes or deletes mail (google_catalogue.py), and it has no unsubscribe operation: List-Unsubscribe is read only to tell bulk mail apart (atlas/integrations/mail_types.py) (audit-muse email-management 1, 2).
- "including search, attachments, drafts, sending, labels and unsubscribing." → "including search, attachments, drafts, sending and labels." — In SKILL.md: Atlas has no unsubscribe operation (audit-muse email-management 1).
- "- Google Contacts (the `using-google` skill) to look up a recipient's address in Google. - Outlook Contacts (the `using-microsoft` skill) to look up a recipient's address in a Microsoft account." → "- `FindContacts` to look a recipient up in Google and Microsoft contacts, among people the user has emailed and in their company's directory." — In SKILL.md: FindContacts is Atlas's tool for both (audit-muse email-management 5).
- "If nothing here fits, look on the web for a maintained API or MCP server and set it up with the `custom-connector-setup` skill, or build a custom connector." → "If nothing here fits, offer an app on the Connectors page with `AskToConnect`; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill)." — In SKILL.md: Atlas can't set up or build a connector from the chat; an app is connected on the Connectors page (AskToConnect) and a hosted MCP server is added there under Custom MCP connections (audit-muse X1).
- "only to download an attachment or move mail between folders, which the Outlook Mail connector cannot do." → "only for what `SearchMicrosoftMethods` doesn't offer." — In SKILL.md: False for Atlas: ReadConnectedFile reads an Outlook attachment and CopyToCloudComputer copies one, and RunMicrosoftMethod moves mail between folders (audit-muse email-management 6).
- "- For a crowded inbox, unsubscribing from repeat senders or archiving a whole category saves more time than trashing messages one at a time." → "- For a crowded inbox, archiving a whole category saves more time than archiving messages one at a time, and the user can unsubscribe from repeat senders." — In SKILL.md: Atlas archives rather than trashes and has no unsubscribe operation (audit-muse email-management 1, 2).

## Merged: wtd's "Email reply standards"

Its two rules come in as the section "Reply in a thread", as decided, with reply-all phrased as the
default when the user hasn't said otherwise. Muse's text is unchanged. SOURCE.json's entry marked
`merged` names the template, its creator and the file it fed.

## Added

- "- Unless the user says otherwise, reply to the latest message in the thread, not an older message higher up." — rule 1.
- "- When the user hasn't said otherwise and several people are on the thread (To and Cc), reply to all of them. Reply to the sender alone when the user says so, or when they are the only recipient and a one-to-one reply is clearly meant." — rule 2, as a default.

## Not taken

- "Never send external email without the owner's explicit OK." — every send goes out from its card.
- "Match their email tone (usually more formal than Slack)." — "Draft and send" already matches the tone the user wants.

## Replaced

- "Find, triage, draft and send email from the right mailbox, keeping the thread, the recipients and the user's approval exact." → "When the user asks about their inbox or email, wants a message found ('did Dana write back?'), mail sorted or cleaned up, or an email drafted, replied to or sent from Gmail or Outlook, read this before you search, draft or send. Buyer replies in a sales pipeline are sales-inbox; a chat or text message is messaging." — The description now says when to load the skill, in the words a user asks with (skill picking, 2026-11-05).

## Browser steps go to a computerUse Subagent

- Since 1 Nov Atlas's chat never clicks, types or scrolls in the browser: it sends every browser step to a computerUse Subagent with Task (atlas/harness/delegating_prompt.py, the Screen rule), and only that Subagent holds ProposeElementClick (atlas/tools/offered_toolsets.py). When this skill was first imported, Muse's `browser.browse` was renamed to "your own browser tools" and the task's steps became the agent's own; the mapping table now renames it "a computerUse Subagent through Task", so Muse's line is copied as captured with that rename, and the entries that made its steps the agent's own are gone.
