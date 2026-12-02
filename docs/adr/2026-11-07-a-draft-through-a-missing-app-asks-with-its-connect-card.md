# A draft through a missing app asks with its Connect card

Amends [A Connect card is a row under the answer](2026-10-22-a-connect-card-is-a-row-under-the-answer.md).

Partly superseded by [A draft asks which app when several fit](2026-11-07-a-draft-asks-which-app-when-several-fit.md):
the card goes to the app the user named, or the one offered app that fits; where several fit and
the user named none, Atlas asks which first instead of picking Google.

When the user asked for an email and had no mailbox connected, Atlas wrote the email as chat text
and offered in words to connect one (A34, A37, A59). A Slack post said "card's below" with no card
(E102). Only `AskToConnect` made a Connect card, and the model often didn't call it.

Grok Bot doesn't leave this to the model. "The connect card is host-authored. InstallPlugin and
AddMcpServer emit it themselves", and "Install a missing connector with InstallPlugin without
asking; its connect card is the ask"
(`~/code/atlas-studies/grokbot/skills/managed/add-connector/SKILL.md:18,24`). Atlas now does the
same on the path it controls:

- **The tool puts the card up.** In a chat, a `DraftExternalMessage` email with no mail account
  connected, or a Slack message with no workspace, puts up the Connect card for the first app the
  Connectors page offers that does that work (Google before Microsoft for mail). It goes through
  `AskToConnect`'s own path (`atlas/tools/missing_app.py`), so the rules on one card per connector
  and on apps that can't be connected still hold. The call ends the run, as `AskToConnect` does.
- **Any call's Connect card is asked like AskToConnect's.** The task waits on the user's answer
  (`agent._waits_on_the_user`). The card's call is the step that connecting, or Not now, resumes
  (`connect_search.ASKS_THE_USER`), and its notification names the card's connector.
- **The prompt says the card is the ask.** `AskToConnect`'s description and catalog hint say to ask
  for a missing app without asking first, and never to offer it in words.

Outside a chat nothing changes: a routine or Atlas's own work reports a stuck card with a Connect
fix, as before. A text (iMessage) needs a Mac, not a connection, so it is left out.

## Considered options

- **Only the prompt.** Rejected. The rule to ask with `AskToConnect` was already there, and the
  model still wrote prose.
- **Every tool of an unconnected app puts up the card.** Not now. An unconnected app's tools
  aren't in the chat's catalog, so the model can't call them. The draft tool is the one it can
  call for every channel.
