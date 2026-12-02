---
name: stalled-loop-follow-ups
description: "Use when the user asks what is stuck, who owes them something, or wants nudges drafted for candidates, interviewers, or a hiring manager."
---

Inputs: the tracker, plus anything the user pasted or forwarded since the last check.

What counts as stalled, unless the user set their own bar:
- A candidate waiting on feedback more than two business days after an interview
- A scorecard missing more than one day after the slot
- An offer out past the date the candidate was asked to answer by
- A scheduling request older than three days with no loop booked
- A candidate who has gone quiet after two touches
- An interviewer who has not accepted an invite inside 24 hours of the loop

Steps:
1. Re-read the tracker and fold in anything new first.
2. Group by who is holding it up: the user, an interviewer, the hiring manager, or the candidate. Sort each group oldest first.
3. One line per item: candidate, role, stage, days stuck, and the single action that unblocks it.
4. Draft the nudge for each one. Three to five sentences. Name the specific thing you need and a date to answer by. Keep candidate details out of anything headed for a group channel.
5. Update the tracker with the date you checked and a note that a follow-up is drafted.

Output: the grouped list, then the drafts ready to copy. Never send on your own. With their mail connected, leave each one as an unsent draft (SaveEmailDraft) and say it is sitting there. When the user asks you to send one, DraftExternalMessage puts it on its review card and it goes only from there.

When the same item stalls twice, say so and raise it: name the person, the days lost, and what it is costing the loop.

Save under the hiring folder.

The hiring folder is a folder, `hiring/`, in the Project selected for this work (project_list), holding the tracker and everything this skill saves. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it.
