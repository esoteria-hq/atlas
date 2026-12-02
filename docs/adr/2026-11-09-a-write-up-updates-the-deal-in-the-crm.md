# A write-up updates the deal in the CRM

Status: accepted (2026-11-09).

After a meeting with someone from outside the user's company, the write-up now updates the deal
the call was about in the user's CRM: a next-steps note in the team's format, the next step, the
close date only when the customer stated one, and the people from the call who aren't in the CRM
yet, added as contacts. Until now a write-up run "sends nothing and changes no record"
(`skills/meeting-write-up`), so after every call the user drafted nothing by hand but still
updated the deal by hand. The developer decided, in a gap check against Grok Bot's sales use,
that Atlas does it by default, and gave the user a switch to turn it off.

How it runs:

- The write-up's skill says what to change and how (`skills/meeting-write-up`, Updating the
  deal); the write-up run is told whether to do it (`brief_execution._crm`): on until the user
  switches it off in chat (`UpdateBriefNotes` action `set_crm`, kept in the `write_up_crm` table), and once
  per meeting, so a rewrite changes nothing more. The write-up routine's mandate names the deal
  update only while the switch is on, so Auto Review reads the update as the routine's own job
  when it is on, and as nobody's request when it is off.
- Off, and on a rewrite, code holds the line, not only the instructions: the run is given no
  `EditCrmRecord`, and the action decision refuses the CRM's own change actions through
  `RunAppAction` before any card is made (`atlas/tools/write_up_crm.py`). A model that tries
  anyway changes nothing there and brings the user no card for something they switched off. This
  holds for any write-up run, whatever the source of the meeting's record. It does not cover a
  CRM the user reached through an MCP connection of their own, or the CRM's website in a
  cloud-browser session; the run's instructions alone keep it from those.
- It finds the deal through the Rolodex: code tells the run the open deals with a CRM link on the
  company pages of the attendees from outside the user's company, counted
  (`brief_execution._deals_told`). With one, the run updates it when the call was about it. With
  more than one, it updates one only when the call itself names it (its title or what was said
  names the deal, its product, or an amount or terms only that deal carries), since the same
  people and company sit on every deal there; whether the call does is the model's judgment.
  No open deal, or several the call doesn't name, changes nothing; the write-up names each open
  deal and asks which one the call was about. A live check with two open deals updated one of
  them on a call that named neither, two tries in two, while the rule was in the skill alone.
- A person whose add already waits on the user's card from an earlier write-up is not proposed
  again: the run is told who waits, and the fence refuses a CRM change naming them
  (`write_up_crm.waiting_people`), so the write-up says the add waits on its card instead of
  bringing a second card or calling them added.
- Each change goes through the one action decision like any other CRM edit
  (`docs/adr/2026-11-05-one-action-decision-answers-two-questions.md`): the deal through
  `EditCrmRecord`, a new contact through the CRM's own create action (`RunAppAction`). The user's
  permission level, Auto Review and the floor hold what they would hold; what went without a card
  is a Result in Today's output, and what they hold waits on its usual card.

## Why not Grok Bot's way

Grok Bot's call-follow-ups template (`marketplace/bots/call-follow-ups/routines/new-call-watch.md`
in the study, lines 13 to 18) stages the same changes as a diff and applies nothing until the
owner answers yes. Atlas already decided keeping the CRM current is its job, not a decision for
the user (`docs/adr/2026-10-15-atlas-edits-crm-records-without-a-card.md`), so by default the deal
is updated without them; a user who wants a look first sets the CRM's Update records to Needs
approval, and every change waits on its card.

## Considered options

- **Stage a diff and wait for a yes, as Grok Bot does.** Rejected: keeping the deal current is
  Atlas's job, and it would bring a card after every call.
- **Tell the run only, in its instructions, to leave the CRM alone when switched off.** Rejected:
  a model slip would change the deal anyway when the CRM's updates are on Always allow, or bring
  a card on Auto-review for something the user switched off.
- **Switch it off by saving the user's own version of the write-up skill without the step.**
  Rejected: a switch the user flips back is clearer than an edited copy of the skill, and the
  write-up's other switch (which meetings get one) is already `UpdateBriefNotes`.
- **Keep it out of the write-up, in a routine of its own after each call.** Rejected: the write-up
  already reads the transcript and the Rolodex once; a second run would read them again.

## Consequences

This reverses, for the deal a call was about, three earlier rules: the write-up skill's "changes no
record", `docs/adr/2026-10-10-atlas-keeps-its-own-rolodex.md`'s "Atlas does not keep the rep's <!-- allow-word: rep -->
CRM up to date in the background", whose worry was a second writer fighting the CRM's own AI
updates, and `docs/adr/2026-10-23-the-rolodex-is-an-llm-wiki-of-markdown-pages.md`'s "change the
user's CRM only on request stands". Contradicts both ADRs, but worth reopening because without it
the user still updates the deal by hand after every call, which the gap check found Grok Bot's
sales use does for its owner. Atlas writes only the next step, a note, a close date the customer stated and new
contacts, never the stage or amount, and only when one deal fits. A user's own version of the
write-up skill made before this keeps their text and so lacks the steps until they ask for the
change again. The switch shows nowhere in the app yet: the user turns it off or on in chat.
