# What changed

This package is Atlas's own adaptation of the sources SOURCE.json lists. Template skills from Grok
Bot's marketplace were merged into it (`.scratch/template-skills/spec.md`, "Merges"; SOURCE.json
lists each, `merged`): their useful lines folded in, in this package's style, and the rest left out.
Every addition below is quoted with where it came from; every line left out of a merged skill is
named with why. Lines false about Atlas never came in: the template's own bot, its folders and
setup file, teammate bots and their delegation contract, its widgets, and approvals by a yes in the
conversation (Atlas's review card for a send instead).

## Deleted

Nothing was deleted. Atlas's own text is unchanged; the merges only add to it.

## Merged: sequencer's `auto-discovery`

Its title-winner inference and thin-scan rules come in as the sections "Who buys, inferred from outcomes" and "When the evidence is thin". Voice learning is Atlas's GetUserVoice already.

## Added

- "Infer title winners from outcomes: map replies, meetings and won deals to titles and segments, reading the CRM's real field and stage names (crm-work), and propose the winners with the counts behind each. Propose too the ownership filter, the opportunity stage that should pause outreach, and any do-not-touch flag the CRM already carries." — the CRM lane, steps 1 to 4
- "From a tracker's existing rows, infer the region and channel mix. Never invent contacts to fill an empty sheet." — the Tracker lane, steps 2 and 3
- "Propose; never save an inference the user hasn't confirmed. Never silently overwrite confirmed context: show what would change and ask." — its opening and "Never silently overwrite a confirmed card. Diff it and ask."
- "Fewer than about 5 usable outbound samples: say the voice scan is thin, ask for about 3 pasted emails or a CSV, and don't draft cold copy from it." — Thin-scan honesty
- "A CRM that is empty or unreadable: skip title and segment inference, and ask for a seed list." — Thin-scan honesty
- "Conflicting signals, such as a formal and a casual voice or two title clusters: put the conflict to the user. Never average two voices into one." — Thin-scan honesty
- "A connector that fails mid-scan: take pasted material instead, and say what could not be read." — Thin-scan honesty
- "Never claim discovery is complete when coverage is partial. Say what you inferred and what you still need." — Output

## Not taken

- "Persist only what the user confirms, and persist it to `/workspace/sequencer/state.md` as this" — the template's own bot and its folders, which Atlas lacks
- "Scan sent outbound plus threads with a positive reply or a booked meeting." — voice learning is GetUserVoice's; cold-outreach's voice rules cover a thin style
- "surface the conflict in a widget" — clarifying widgets; Atlas asks with SendToUser (type widget) when a choice is missing
- "One card at a time, or a short stack:" — the bot's confirm widgets; Atlas proposes in chat

## Description

- `description` rewritten in Grok Bot's built-in pattern (the moment, what it comes before, the neighbouring skill by name): the old line said what it holds, not when; it now says it is the kept facts and learn-the-product the first gathering, the developer's decision (2026-11-04, .scratch/verification-2026-11-03/phase-d/decisions.md; issue 64).
