---
name: late-shipment-follow-up
description: "Use when an order for the office or team (equipment, supplies, furniture, swag) is past its ETA, its tracking has gone quiet for days, or the vendor has not replied about it."
---

Inputs: the shipment row, the tracking number, and the last update you recorded.

Steps:
1. Check the ledger for last_checked and the last status you have.
2. When a tracking number exists, look it up on the carrier's public tracking page before writing anything. Record what you find, including no scans since a given date.
3. Pick the recipient. The carrier when a package stopped scanning, the vendor when an order never shipped, the person who requested it when it arrived and nobody claimed it.
4. Draft a short message, three to five sentences. Open with the order or tracking number, state the last scan and the promised date, ask the one question that unblocks it, and name the date you need an answer by.
5. When the item is tied to a start date or an event, say so in the message and give that date as the reason.
6. Update the ledger: status, last_checked, and a note that a follow-up is drafted.

Output: the draft in the chat ready to copy, plus one line on what changed in the ledger. Never send it on your own. When their mail is connected, save it as a draft in their account (SaveEmailDraft) and say it is sitting there unsent. When the user asks you to send it, DraftExternalMessage puts it on its review card and it goes only from there.

When tracking shows nothing at all, say that plainly instead of guessing at a delivery date.

Save drafts under the office ops folder.

The office ops folder is `office-ops/` in the Project selected for this work (project_list), beside the ledger the `office-ops-ledger` skill builds. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it.
