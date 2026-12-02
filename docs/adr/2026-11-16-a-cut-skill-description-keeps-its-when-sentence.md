# A cut skill description keeps its when sentence

Status: accepted (2026-11-16). Extends
`docs/adr/2026-11-05-a-skill-list-past-its-budget-cuts-template-and-connector-skills-first.md`.

The skill list is past its 2% in every chat, so some descriptions are always cut. Measured
2026-11-15 on deepseek-flash, 167 Template skill descriptions were cut to about 138 characters
with nothing connected, and 376 to about 64 with eight apps. The cut was a plain chop at N
characters plus "…". A description whose "Use when…" sentence came second lost it, lines ended
mid-word, and nothing told the model that descriptions were cut: it searched for a skill once in
634 eval runs.

Grok Bot cuts a description by its sentences. It keeps the first later sentence that says when to
use the skill (`TRIGGER_OPENING`: "Use when…", "When the user…", "Trigger on…", "Best for…"),
then whole sentences from the start while they fit. Otherwise it ends at a sentence, clause or
word end, never on a dangling word or inside a code span
(`skill-catalog-description-truncation.js`, gate `skillCatalogSemanticTruncation`). Under a cut
list it says "Some descriptions above are shortened or left out, to save space. Call Skill with
query to search the full descriptions.", and the "not listed" notice takes that line's place when
skills were left out (`skill-tool.js`, `searchNudge`).

Atlas takes both, in its own code. `description_cut.cut` makes the cut, with Grok Bot's trigger
openings, dangling words and back-off limits, and keeps Atlas's one-character "…" as the mark.
`instruction_parts.SHORTENED` is the line under a cut list, in Grok Bot's words. `OMITTED` stands
alone in its place when skills were left out, and either line counts against the list's room.

Atlas leaves the rest of Grok Bot's budget:

- **The protected set** (canvas, purchases, the errand skills, site playbooks kept whole). Atlas
  never leaves a built-in skill out, and it cuts Template and connector skills first instead
  (the 2026-11-05 ADR).
- **Usage ranking**, which keeps the skills used most whole. Atlas's order stays the one the
  2026-11-05 ADR set, the same for every user.
- **Short descriptions.** No skill has a second, shorter description to fall back to.
- **Leaving Template skills out of the list.** This was rejected in the 2026-11-05 ADR: a model
  can't search for a skill it doesn't know exists.
- Its handling of Chinese and Japanese text, its cache, and its filter that ignores words of the
  skill's own name. None of these changes what Atlas's descriptions cut to.

## Consequences

- A cut line can start at its when sentence with no mark before it, as Grok Bot's does.
  `skill_list_changes` reads such a line as unchanged only while it is the description's last
  sentences, and a line with "…" while its parts appear in the description in order
  (`description_cut.is_cut_of`).
- When the when sentence alone is longer than the room (often at 64 characters), the cut falls
  back to the description's start, as Grok Bot's does.
- On `evals/skill_picking` the new cut and its line pick the right skill as often as the chop
  did, no more: 187 of 234 (two runs: 192, 182) against 186.5 (four runs: 191, 192, 184, 179),
  inside the runs' own spread, and no request moved by half its runs
  (`evals/skill_picking/results/2026-11-16-findings.md`). It is kept for what the list reads like
  and says about itself, at no cost to picking; the model searched in 4 of 936 case runs with
  the line and 3 of 936 without.
