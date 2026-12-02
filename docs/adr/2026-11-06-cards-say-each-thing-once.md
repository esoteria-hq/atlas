# Cards say each thing once, as Grok Bot's do

Status: accepted (the user, 2026-11-06; mock-up: https://claude.ai/artifact/2jrueh6tWDRik7JbGD22ZB)

Cards already took Grok Bot's layout (`2026-11-02-cards-take-grok-bots-layout-in-atlas-look.md`),
but side by side with Grok Bot's they still said too much: a time on every card, a kind after
the app ("HubSpot · CRM change"), the channel named three times on a Slack card, a grey summary
under every title repeating it, "Auto Review held it: …" sentences, web addresses and Mac names,
red reasons, and Edit and Dismiss beside every yes. Grok Bot shows none of that, and no card of
its shows a time.

So every card, in a chat and on Needs you, keeps to what the user needs to decide:

- **Top line:** the app's icon and name alone ("Slack", "Messages", "HubSpot"). At its right, the
  Grow/Save/Answer tag off a chat, the result once decided (Sent, Didn't send), and never a time:
  the top line has no slot for one. Needs you's rows end with the tag too, not a time.
- **Said once:** the title is what the card is about (an email's too; its subject is a field).
  No grey summary under it, no field repeating it, no web address after a name, no "Auto Review
  held it" sentence, no line saying why a card always asks. A warning is one grey line above the
  keys, never red; a failed card's reason is grey under its title and its pill says it failed.
- **Keys:** Discard for a draft, Deny for an action, the yes last; Always allow where a rule can
  cover it; no Edit (a draft's fields are inputs, and a click on any other card's words opens its
  editor); "Save draft" on an email; a send's key says Send, its title names who it reaches.
  Needs you adds a quiet Not now; a chat card has none, since the user's next message answers it.
- **Shorter bodies:** a meeting change is its title, when (a moved one's old time struck
  through), who is told, and Your day folded; a credit spend, a campaign and a purchase each
  say their facts in one line, with a campaign's emails under Details and a purchase titled
  "item · amount".
- **Chat-only cards:** the question has no top line and a click on an option answers it, its
  own words behind "Something else…", put away with Skip; the Connect row is Grok Bot's (the
  app, its shelf and what Atlas reads there, Connect) with no Not now; a routine set up in a
  chat shows no card at all: Atlas confirms it in its own words, without telling the user how to
  change it.
- **Atlas's own work's cards** (its question, its stuck work, its result): the top line names
  where the work came from ("Linear · ENG-42 · Open", a routine's name), never "Question" or
  "Found"; the kind word shows only when nothing names where it came from (`kindUnlessFrom`). On
  its question and stuck card the key that stops the work reads Stop, not Dismiss; a result keeps
  Dismiss, which only hides it, beside its own Stop.

**Considered Options**

- **Keep the time on cards, shown smaller.** Rejected: the user doesn't want it, and Now, Today
  and Whenever already say when something needs them.
- **A grey "Created routine" line in the chat, as Grok Bot's.** Rejected by the user: Atlas's own
  words are enough.

**Consequences**

- The engine still keeps the Routine cards a conversation saved (`routine.cards`,
  `store.routine_cards`) though no page reads them: removing that table is left for a migration
  of its own.
- Tests that read a card's top line or its words follow these rules; the old 2026-11-02 record's
  "the time at its right" and "a caption under the card" no longer hold.
