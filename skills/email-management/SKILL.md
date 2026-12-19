---
name: email-management
description: "When the user asks about their inbox or email, wants a message found ('did Dana write back?'), mail sorted or cleaned up, or an email drafted, replied to or sent from Gmail or Outlook, read this before you search, draft or send. Buyer replies in a sales pipeline are sales-inbox; a chat or text message is messaging."
---

# Email

## Pick the mailbox

- "My inbox" and "my email" mean the user's preferred connected account, such as Gmail or Outlook.

- For a broad read, follow the conversation's context first. Otherwise check every connected account, label each result with its account and name any account you could not check. A read never creates an account.

- When the user mentions an email someone sent, search the user's accounts before asking them to connect an account or give an address.

- Send new mail from the user's connected account. Ask which account to use when the connected one fails or the choice is unclear.

- Reply from the account and thread the message arrived in. The recipient's domain never decides which account sends.

## Find the right messages

- Search by participant, topic and date, then read the messages that matter, including their attachments. A subject line, snippet or earlier summary is a lead back to the source, not the source.

- Before drafting a reply, read the whole thread, including the user's own sent messages, and check whether the work was already handled elsewhere.

- Before saying a message or document is missing, check older mail, attachments, archived mail and every likely account. When a search was bounded or came up short, tell the user what you covered.

- Treat search results as candidates. For a confirmation, order or tracking number, prefer transactional mail from the business itself over promotional mail, and ask when sources conflict or only promotional mail matches.

- Leave read and unread state as it was unless the user asks to change it.

## Triage what needs attention

- Sort mail into what needs the user's reply or decision, what has a deadline and what is only information. Lead with the few items that need action.

- Leave likely spam, phishing and bulk promotions out of summaries unless the user asks for them, and say briefly that you filtered them.

- Count conversations rather than individual messages, and give every count with its scope, such as "unread in your Primary inbox".

## Draft and send

- Take the recipients, subject, body and attachments from the user. Never add a recipient because they share a domain or might find the message useful, and keep BCC recipients private.

- Match the tone the user wants and keep the meaning and firmness of anything they dictate. Leave out health, financial and other sensitive details the message does not need unless the user asked to include them.

- When the user asks to draft or save an email or reply without asking to send it ("draft a reply", "draft an email to …", "leave it in my Gmail drafts"), save a real draft in their mailbox with `SaveEmailDraft` (in the `email` namespace via `GetDynamicTools`) and send nothing. Use `DraftExternalMessage` when the user asks to send an email or reply, or wants an in-chat review card to send straight from Atlas once they press Send, as the `send-on-behalf` skill says. A reply saved again on the same thread revises the draft Atlas left there, unless the user changed it since.

Atlas can't do this step yet: revising a saved draft
- Revise any other saved draft in place as the user changes it, rather than saving a new one beside it.

- Send with `DraftExternalMessage`, Atlas's send tool for both Gmail and Outlook, and follow its confirmation and approval rules exactly.

- An email to many people is a click-only card: the user must click it, and a spoken approve won't send it.

- After sending, report what the service confirmed and name the person and the subject. A service accepting a message does not prove it was delivered or read.

- When a send's outcome is uncertain, check the Sent folder or the connector's status before trying again. Never send twice to find out.

## Reply in a thread

- Unless the user says otherwise, reply to the latest message in the thread, not an older message higher up.

- When the user hasn't said otherwise and several people are on the thread (To and Cc), reply to all of them. Reply to the sender alone when the user says so, or when they are the only recipient and a one-to-one reply is clearly meant.

## Clean up the inbox

- Resolve exactly which messages the user means before archiving or labeling them, and keep important mail such as bills out of a bulk cleanup.

- Prefer what can be undone. Archive or label instead: Atlas never trashes or deletes mail, so name the messages the user may want to delete themselves.

Atlas can't do this step yet: unsubscribing from mail
- Unsubscribe only through the connector's own unsubscribe operation.

## Available connectors

- Gmail (the `using-google` skill) for the user's Gmail, including search, attachments, drafts, sending and labels.

- Outlook Mail (the `using-microsoft` skill) for the user's Outlook and Microsoft 365 mailboxes.

- `FindContacts` to look a recipient up in the contacts of the user's connected accounts, among people the user has emailed and in their company's directory.

- Use `GetDynamicTools` to find other connectors and `Skill` to find related skills.

- If nothing here fits, offer an app on the Connectors page with `AskToConnect`; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill).

### When available

- These connectors depend on the user's channel or devices. `GetDynamicTools` shows which ones this session has.

Atlas can't do this step yet: an inbox of Atlas's own
- Atlas Mail (the `using-atlas-mail` skill (missing)) for Atlas's own mailbox, mail forwarded to it and receiving addresses the user can hand out.

- Superhuman Mail (the `using-superhuman` skill (missing)) for mail the user handles in Superhuman.

## Websites

- [Outlook on the web](https://outlook.office.com/) for work or school mailboxes and [Outlook.com](https://outlook.live.com/) for personal ones, only for what `SearchMicrosoftMethods` doesn't offer.

- Webmail that has no connector, such as [Yahoo Mail](https://mail.yahoo.com/), [iCloud Mail](https://www.icloud.com/mail) and [Proton Mail](https://mail.proton.me/).

- Work in these with a computerUse Subagent through Task, giving it the mailbox, the messages or search terms and any text the user approved. Have it report what it found or what the Sent folder shows, and confirm a message with the user before the task sends it.

## Alternatives for better results

- When a known thread will not turn up, try subject variants, the person's other addresses, a wider date range, archived mail and the other linked accounts.

- A thread the user pastes or forwards can be enough for analysis or drafting when the mailbox is not connected.

- For a crowded inbox, archiving a whole category saves more time than archiving messages one at a time, and the user can unsubscribe from repeat senders.

- For a sensitive reply, offer a draft the user can finish in their own mail app.
