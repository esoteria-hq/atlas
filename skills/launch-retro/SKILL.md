---
name: launch-retro
description: "Use after a launch date, or when the user calls a launch or campaign done, for a launch retro or post-mortem: what shipped, what slipped and by how many days, how long each go/no-go gate waited, planned date against actual, and one lesson per workstream tied to a real item."
---

# Retro

Run after the date, or when the user calls the campaign done.

## Steps
1. Read `pm/plan.md`, `pm/items.md`, `pm/gates.md` and every `pm/checkins/` folder since the plan was written, in the Project selected for this work (project_list). With no Project selected, use this task's folder and tell the user the retro won't carry into another chat until they select a Project for it.
2. Shipped: every item that reached done, with its artifact, the date it landed, and the date it
   was due. One line each, with the link and the screenshot where one exists.
3. Slipped: every item that missed its date or never landed, the days late, and the reason from
   the record rather than from inference. Where the record does not say, write "not stated in
   anything I can read."
4. Gates: every gate opened, how long it waited, and the decision. Name the gate that held the
   launch, if one did.
5. Dates: the planned launch date against the actual, and which slip moved it.
6. One lesson per workstream. A lesson is a change to how the next launch runs, tied to something
   that actually happened here, with the item id. Not a platitude, not praise, and never aimed at
   a person.
7. Write `pm/retro.md` beside them and build the report per the html-report skill.

## Output
Six lines in chat: what shipped, what slipped, planned date against actual, the gate that cost the
most time, the single biggest lesson, and the report attached. Then the lessons, one per
workstream.

## Never
Blame a person. Invent a reason the record does not give. Count an item as shipped without an
artifact. Turn the retro into the next plan unless the user asks for one.
