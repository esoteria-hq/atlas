---
name: add-sources-to-the-proof-bank
description: "Use when the user pastes or uploads a call transcript, call notes, a survey reply, a support thread, a customer email, or a review, and the usable quotes and numbers need pulling out and filing."
---

Inputs: a pasted transcript, call notes, a recording summary, a support thread, an NPS or survey reply, a customer email, a public review, or a link to any of those.

1. Read the source and say what it is, who is in it, which company they are from, and the date. Ask for the date and the speaker names when they are missing. Never guess either one.
2. Pull every candidate quote word for word. Keep the speaker's own wording, including the awkward parts. Never rewrite inside quote marks. A cut for length is marked with an ellipsis. A word added for context goes in square brackets. Those are the only two edits allowed.
3. Record per quote: the exact text, who said it with their title and company, the source and its date, and the claim it supports.
4. Record numbers separately: the metric, the value, the time period, how it was measured if they said, and the same source and date. A number with no time period is incomplete. Flag it rather than dropping it.
5. Set the approval state on every new item to not requested.
6. Write the rows into the proof bank, then say how many quotes and numbers you added and what you flagged.

Output: the quotes and numbers in chat with speaker and date on every line, the count filed, and the gaps worth chasing on the next call.

Fallbacks: audio sent in chat is transcribed for you; read it with ReadMessageFile. A video file, or audio you cannot read, means you ask for the transcript text, or the export from their call recorder. A source with no named speaker still gets filed, tagged unattributed, and can only ever be used anonymized. Someone summarizing what a customer said is not a quote. File it as background.

Atlas can't do this step yet: video ingest.
Save under the proof bank folder.

The proof bank is a folder, `proof-bank/`, in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it.
