# A skill list past its budget cuts Template and connector skills first

Status: accepted (2026-11-05).

The prompt lists every skill as `- name: description`, held to a share of the model's window, and the
model picks a skill from that one line. Grok Bot cuts an over-budget list by shortening every
description alike; Atlas did the same. Atlas's list is far longer than Grok Bot's (346 skills with
nothing connected, about 500 with a few apps, where Grok Bot lists about 70), because it also
lists the 218 skills taken from Grok Bot's marketplace templates, which Grok Bot keeps out of its
prompt, and each connected app's connector skills. So the cut fell on every skill, the ones Atlas
picks most from among them.

Now the descriptions of Template skills and connector skills are shortened, then dropped, before
any other is touched (`skill_guides.cut_first`, `instruction_parts.skill_list`). Atlas's own
skills, Grok Bot's built-in skills, Muse's, the imported sales and marketing skills, the connector
guides and the user's own keep theirs whole the longest. No skill leaves the list to save room,
and every one still loads by name and is found by a query.

The share stays 2% of the window, as Grok Bot's (`instruction_parts.LIST_SHARE`). The descriptions
rewritten to say when to load a skill made the list about 79K characters with nothing connected,
past the 72K that 2% gives the default model, so every chat shortens some Template skills. 2.5%
(90K) lists them whole, and deepseek-flash picked the right skill less often with it: 89.25 of
138 against 98 at 2% (four runs against six), loading no skill at all more often. A longer
list is skimmed, not read; room for the skills Atlas picks most from is what helps.

On `evals/skill_picking`, this order alone took deepseek-flash's right picks with eight apps
connected from 26.75 to 35.5 of 69 (four runs each); with the descriptions rewritten to say when
to load a skill, from 44% to 71% overall (`evals/skill_picking/results/2026-11-05-findings.md`).

## Considered options

- Leave Template skills out of the prompt, as Grok Bot does, and reach them by `Skill` query
  alone. Rejected: Atlas's word search found the right skill for about a third of whole-sentence
  requests, and a model can't search for a skill it doesn't know exists.
- List Template skills by name only, grouped. Rejected for now: it saves tokens at a cost to
  picking nobody has measured, and picking matters more than the tokens.
