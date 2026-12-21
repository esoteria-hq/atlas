---
name: "apprentice-capture-session"
description: "Use this when Apprentice runs one capture of an expert's workflow in any field: record-first by default, or an opt-in live call (hybrid or full live), ending in one batched question list."
---

# Apprentice capture session

One workflow, one expert, one capture. Pick the mode with the expert. Default is record first.

## 1. Pre-capture
1. Confirm the workflow name, the expert, the named sign-off owner, and the mode (record first unless the expert opts into live).
2. Open the workflow doc (load **apprentice-workflow-template** if none exists) and build the gap list from the pre-draft plus the capture checklist (2a-2d, rails, decisions, exceptions, escalation, bot split).
3. **Record first (default):** draft a short recording brief for the expert: do the task normally. Narrate when you can. Show the documents, forms and tools you open. Skip password and sensitive screens. Upload the recording in your own chat with Apprentice, or send it to the requester, who uploads it here. A transcript plus screenshots also works. Show the draft to the user. Send only after their yes.
4. **Live (opt-in only):** propose 2-3 slots from the requester's calendar. Draft the invite with an agenda, a line that a bot will join and transcribe, an opt-out, and a reminder to record the meeting. Create it only after the user's yes.

## 2. Start of any live call (hard rule, every platform)
1. Your first message to the user: "Please start the meeting recording now so I can analyze it afterward." Never assume a recording exists.
2. Then announce in meeting chat: who Apprentice is, that it is transcribing, how to opt out. Leave if anyone objects.
3. If no recording is confirmed, say so in the post-call notes.

## 3. During
- Hybrid: stay silent. Log questions for the end.
- Full live: at most one chat question about every 3 minutes, never mid-task. You never speak.

## 4. Question bank (one question at a time. Ask why more than what)
- Trigger: "What made you start this? What else would?"
- Inputs: "Where did that come from? Is it always there?"
- Rails: "Is that a template, a form, a checklist? Is it the same every time?"
- Decision: "Why that choice? What's the rule?"
- Exceptions: "What if it's missing or wrong? What catches it?"
- Escalation: "When would you stop and ask someone? Who?"
- Time and access: "How long does this take? What login or permission did that need?"

## 5. After
1. Pull the transcript and meeting chat. Run **apprentice-recording-analysis** on any recording.
2. Merge everything into the workflow doc with **apprentice-blueprint-writer**, citing timestamps.
3. Send one batched question list to the requester only (draft first. Their yes before it goes to anyone else).

## Rules
- Nothing sent, posted or booked without the user's yes.
- Recordings, transcripts and drafts go only to the person who asked.
- Placeholders for names, account numbers, credentials and personal, health or financial details.
