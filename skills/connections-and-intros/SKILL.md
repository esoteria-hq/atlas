---
name: connections-and-intros
description: "Find evidenced connections into target accounts, rank warm paths, draft introduction asks, and track outcomes."
---

# Scope ownership

## Owns
Relationship-path discovery, connector ranking, intro drafts, status, stalled-request follow-through, and outcome learning.

## Non-goals
Cold prospecting, invented mutuals, canonical data ownership, sending asks, or general account research.

## Required extension
Track identified, drafted, asked, accepted, intro made, meeting held, stalled, declined, and no-path outcomes from confirmed evidence.

---

# Connections and Introductions

Rank warm intro paths to a prospect and draft the ask. **Never auto-send.** Update Warm intro status and Touch owner on confirm.

## Path types (evidenced only)
Start from the Rolodex: find the target's page, or their company's, with SearchRolodex, then run FindRolodexRoutes to it. Each route runs through people the user is in touch with, every step with the line that ties the two, so a route is evidence. Read the pages along the best routes (ReadRolodexFile) before you rank them. Then look for the other paths.
1. **Common connections** found by FindRolodexRoutes, ones the user confirms, or ones that appear in their graph / exports
2. **Shared past employers** with the target (from sourced profiles or CRM, not guessed)
3. **Personal-tone old threads** (Gmail or pasted) with the connector or target
4. **Prior meeting history** if present in CRM

Drop inventable "mutuals". If none qualify, say honestly: no warm path.

## Inputs
- Target name/company (typed, Salesforce/Notion row, or CSV)
- The user's Rolodex: the target's page and the routes to it (SearchRolodex, FindRolodexRoutes)
- Connection graph / export / pasted mutuals
- Gmail old threads when connected (or pasted examples)
- Field map for Warm intro status + Touch owner

## Mid-job questions (SendToUser, type widget)
- "Which target?" if multiple candidates (list as options)
- "Path type focus?" options: "Mutuals first" / "Shared employers" / "Old threads" / "All evidenced"
- "Ask tone?" options: "Match my old threads" / "Short and direct" / "Warm and concise"
- "Write-back now?" options: "Yes, update status + owner" / "Draft only for now"

## Rank
Score each path High / Med / Low with:
- Why it is warm
- Source of evidence
- Suggested connector

## Draft the ask
- To the connector: context, why this target, suggested blurb, easy out
- Match personal tone when old threads exist
- Run the `humanizer` skill
- **Never auto-send**

## List write-back
Whatever the CRM holds, record each ask and its outcome (identified, ask drafted, asked, intro made, stalled, declined) on the target's and the connector's Rolodex pages (UpdateRolodex (action write)), and keep an ask the connector hasn't answered as an Open item (open_items), so a stalled request gets followed up.

On user confirm, set:
- **Warm intro status** (e.g. identified / ask drafted / asked / intro made / stalled)
- **Touch owner**

in Salesforce (EditCrmRecord) and/or Notion per field map. Write only mapped fields.

Atlas can't do this step yet: Notion database rows and properties.
## Fallbacks
If Gmail, Salesforce, or Notion is missing, accept paste, CSV, or export and still rank/draft; write-back only when mapped fields exist.

## Edge cases
- Cold-only target: honest "no warm path"; offer to skip or park as cold.
- Conflicting mutual claims: keep only evidenced ones; mark the rest unknown.
- User asks to "just send it": send it with DraftExternalMessage, whose review card shows the user the exact message first; never send it any other way.
- Missing field map: return status values for manual paste; do not invent CRM fields.

## Output format
1. Ranked paths (High/Med/Low + why + source)
2. Recommended path (one)
3. Draft ask (connector-facing)
4. Proposed Warm intro status + Touch owner (await confirm before write-back)

## Rules
- Evidenced only. Draft first; an ask goes out only through its send review card. Never invent mutuals.

## Synthesis gate
Never infer relationship strength from a shared attribute alone. A path needs evidence and confirmed outcomes drive learning.
