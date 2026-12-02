# A draft asks which app when several fit

Supersedes part of [A draft through a missing app asks with its Connect card](2026-11-07-a-draft-through-a-missing-app-asks-with-its-connect-card.md):
the card no longer goes to "the first app the Connectors page offers" when several fit.

Until now, an email draft with no mailbox put up Google's Connect card whenever Google was
offered, Microsoft or not. A user on Outlook got a card for the wrong app, and nothing asked them
first. Grok Bot installs a missing connector without asking, except "Ask in one widget first only
when the user named no service and several plugins fit (Gmail or Outlook, Google or Outlook
Calendar)" (`~/code/atlas-studies/grokbot/skills/managed/add-connector/SKILL.md:18`). Atlas now
does the same:

- **The user named one app.** Their own words in this task name its provider, its tile ("Microsoft
  365") or its product for the work ("Gmail", "Outlook"). The draft puts up that app's Connect
  card, as before. If that app isn't offered here, it says so and makes no card.
- **One offered app fits.** The draft puts up its Connect card, as before (a Slack message; an
  email where only Google is offered).
- **Several offered apps fit and the user named none.** The draft puts up no card and doesn't end
  the run. Its answer names the apps (Google with Gmail, Microsoft with Outlook) and tells the
  model to send the draft's words, then ask which in one question widget. The user's pick is
  their next message, and `AskToConnect` puts up that app's card.

`AskToConnect`'s description and its search's answer give the model the same rule for any kind of
work, calendar included.

## Considered options

- **Keep Google first.** Rejected. It guesses at a choice only the user can make, and Grok Bot
  asks here.
- **The draft puts up the question itself.** Rejected for now. In a chat a question is a
  `SendToUser` widget, sent last, and the widget, its answer and the waiting turn are all read
  from that tool's steps (`question_steps`). A question made inside `DraftExternalMessage` would
  need a second way to ask. Grok Bot leaves this question to the model too: its host emits the
  connect card, not the widget.
