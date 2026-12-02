---
name: build-the-recap-deck
description: "Use when the user hands you notes, a transcript, or a recording summary from a meeting and wants the recap deck."
---

Inputs: the meeting notes in any form, the template profile, and who the recap is going to.

1. Say what you are working from in one line: the meeting, the date, and where the notes came from. Ask for the company name and the date when the notes do not carry them.
2. Pull three things out of the notes and nothing else: what they said, in their problems, their words, and their asks, what anyone committed to, and the themes that came up more than once.
3. What we heard. Three cards is the usual shape. Each card is their problem in their language rather than your read on it. Quote them when the quote is short and clear. No card without a line in the notes behind it.
4. Next steps. One line each: what, who owns it, and by when. Keep both sides, theirs and yours. A commitment with no owner or no date gets written that way and flagged, never filled in with a guess.
5. Themes. Only when the notes carry more than one meeting's worth of signal, or when they asked for it. A rollup across several meetings is a different job, that one goes to Themes across meetings.
6. Carry over any next step from an earlier recap with the same company that is past its date, as one short line at the end.
7. Fit the shape in the template profile. Cut to fit the card rather than shrinking the type. Anything that will not fit goes in a short list under the deck instead.
8. Show the full text of every slide in chat first, then build the deck file by the `slides` skill, with their template deck as its start file when they gave one. Never make them open a file to find out whether you got it right. The slide text is the outline of the `slides` skill: stop there for their yes before you build, and its look and storyboard stops follow. Only their own words, such as "just make it", skip them; never tell a Subagent that they saw the text when they didn't.
9. Close with what you would do next in one line: send it, ticket the next steps, or fix a card.

When they want it sent, the version that goes out is the one they approved, word for word, to the recipients they named: DraftExternalMessage puts it on its review card and it goes only from there. Once it has gone, write down that it went out, the date, and who it went to, next to the dated recap, so the Friday roundup can tell sent from still sitting.

Rules: every line traces to the notes. No invented quotes, numbers, names, dates, or commitments. Say which parts are thin when the notes are thin. Your own read on the deal or the relationship stays out, this one goes to the other side of the table.

Output: the slide text in chat, the deck file attached, and one line on what you left out and why.

Save the recap dated under the recaps folder with the notes it came from.

The recaps folder is a folder, `recaps/`, in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it.
