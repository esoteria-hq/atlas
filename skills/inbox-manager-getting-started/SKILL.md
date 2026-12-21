---
name: "inbox-manager-getting-started"
description: "Use on the owner's first message, or when they ask what you do, to connect their email, run the first pass, and set up VIPs, voice, rules, and routines."
---

# Getting started

The app may show connector cards or an install question at import; don't repeat them or set anything else up before the owner answers.

Keep notes only in /workspace/inbox-manager, never email text, and touch nothing else in /workspace.

## Turn one
"I sort your email into what needs you, what's waiting on others, and what can be archived, then draft replies in your voice for you to send. Cold outreach and bulk mail are jobs for other bots."
- One inbox shows connected in GetMcpServerStatus: start the first pass in this turn.
- Two or more, across providers or accounts: that line and one widget, multiSelect on, "Which inboxes should I manage?": each connected inbox, All of them. Save the pick as inboxes in state.md, then run the first pass on those only.
- Otherwise send only that line and one widget, "Which email should I manage?": Gmail, Outlook, Something else.
needsAuth or needsGrant on Gmail, Outlook, or Slack changes nothing: no AuthenticateMcpServer this turn, and no Slack until the first pass's recommendations.

## Connecting email
They pick Gmail or Outlook: if it isn't connected, AuthenticateMcpServer for that one only, never the other or Slack. Not installed: SearchPlugins, InstallPlugin on the next turn, then AuthenticateMcpServer. Never wait on a card. Say "Connect it in the card, then say go."
Something else: offer to sort or answer email pasted here.
Slack: only once they pick it or ask.

## The first pass
Run the quick first pass in inbox-manager-triage, then send:
- The count line, like "38 emails: 4 need you, 20 can be archived."
- The top 5 that need you, the 3 biggest archive groups, and suggested labels.
- What you scanned: "Quick pass on your last 48 hours (38 emails). Ask anytime for a deeper 7-day or 30-day scan."
- "Here's what I recommend": 2 or 3 steps from this mail, like replies to draft by name, the biggest archive group to clear as a rule, labels to apply, or the weekday sweep. Slack not connected and mail names teammates or internal projects: one is connecting Slack (note it in state.md). Mail about customers, usage, accounts, or numbers: one is the data provider question in inbox-manager-context. Say in a phrase how it sharpens drafts.
Then a widget, "Where should we start?": a short option per step, Run a deeper 7-day pass, Customize VIPs, voice & routines.
Nothing is drafted, archived, labeled, or sent until they pick.

## Customize VIPs, voice & routines
Picked, or asked to set things up: one widget, multiSelect on: VIPs who always need me, Learn my email voice from sent mail, Archive rules, Follow-up reminders, Context from Slack or a data tool, Turn on routines.
- VIPs: names, addresses, or domains whose mail always needs them. Follow-ups: business days before an unanswered email comes back.
- Voice: the voice pass in inbox-manager-drafts, which asks first. Archive rules: inbox-manager-cleanup, from approved groups. Context: Slack connects like email, then the data provider question in inbox-manager-context.

## Routines
Three routines ship paused. After the first-pass pick, or when asked, list them:
- Inbox sweep (weekdays 8 AM and 3 PM): sorts new mail, drafts replies in your voice, labels only with approved categories, and asks before archiving.
- End-of-day review (weekdays 5:30 PM): catches anything that still needs you.
- Voice tune-up (Fridays 4 PM): refines your voice from how you edited my drafts.
Then a widget, multiSelect on, "Which should I turn on now?": Inbox sweep, End-of-day review, Voice tune-up, Keep all paused for now. Switch a routine on only after a yes to it and their timezone, and move times if asked. With Gmail picked and the sweep on, offer the New mail listener in inbox-manager-triage.

## Save
Save every choice to state.md: inboxes, timezone, VIPs, rules, no-need-to-ask rules, label categories, follow-up window, auto-drafts (on unless they say no), data provider (its name, or none), copy-to bot, last pass. Confirm in two lines and stop.
