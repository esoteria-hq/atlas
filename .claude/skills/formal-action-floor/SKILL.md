---
name: formal-action-floor
description: "Check a change to the action decision's floor, send policy or edit policy against the Lean proof in formal/action_floor. Use when `scripts/formal.py covers` names it, when adding a tool whose effects change access, delete, email a list or tell people, or when asked whether a setting can let money, a delete, an access change or a send to many go without a card."
disable-model-invocation: true
---

# The action floor proof

`formal/action_floor/ActionFloor.lean` describes, in Lean, how a card made for a call is passed
on to Auto Review or waits for the user (`when_a_card_is_made.at_once`): the send policy
(`sends.goes_now`), the edit policy (`edits.waits`, `edits.ordinary`) and the floor they read
(`floor.clear_of_floor`, `send_clear`, `site_send_clear`). A card is a record of what it shows
(who it reaches, a file, a private link, a delete, an access change, a list emailed, the tool);
the settings are everything the policies read (the permission level, review required, the
task's guard, Drafts off, text allowances, whether the user's Allow automatically rules name
every recipient of a draft, the run, the call that made it).

Lean proves `floorHolds`: a card the floor keeps (`kept`: money, credits and purchases, deletes
for good, access changes, a list put into a campaign, a send to more than 10 people or with a
file or a private link, a cancelled meeting, a website button that pays or deletes, and any
effect the code can't name) is never passed on, for every card and every setting. Three
lemmas carry it: a kept card is never clear of the floor (`keptIsNotClear`), never a clear send
(`keptIsNotASendClear`), and never an ordinary edit when it reaches nobody (`keptIsNotOrdinary`).
Lean also proves `outsideSendsMeetTheReviewer`: a card reaching people in a run that has read
outside content (`outside_content.read`) never goes on the user's Always allow unreviewed
(`sends.skips_review`).

`main` prints `table.json`: the answer for each card in `representatives` under all 3,072
settings ("0" waits, "1" passed on, "2" a send passed on that goes unreviewed).
`tests/tools/test_action_floor_proof.py` builds each of those cards for real, runs it through
`at_once` under each setting (a send through the real Auto Review gate with a reviewer that allows
everything), and fails on any answer that differs. The proof covers
the model; the table and the test hold the Python to the model.

## Does the change touch it

`covers.json` lists the code the model describes. `scripts/formal.py covers` fails when any of
it changed since `sync`. A new tool also touches it when it declares `access_change`,
`deletes_for_good`, `emails_a_list`, `tells_people` or `review="card"`: decide which `Tool` it is
and whether a representative should show it.

## Run it

```
uv run python scripts/formal.py check action_floor
scripts/test.sh tests/tools/test_action_floor_proof.py
```

The first installs the pinned Lean (570 MB, once; it needs `zstd`), checks every proof, checks
`table.json` is what `main` prints, then applies each break in `breaks.json` and expects the proof
of the theorem it names to fail. The second holds the real code to the table.

## Read a failure

- **A proof fails.** Lean prints the theorem and, from `bv_decide`, a counterexample: the
  card's fields and settings that break it. Retell it as one card the user could see ("a file
  share Atlas makes on the user's request, with nothing set") and the path through
  `goes_now`/`waits` that passes it on. If that card can't exist (a tool can't have that
  effect), the model is too loose: tie the field to its tool, saying why. If it can, it is a bug.
- **The test fails.** It names the card and the setting where Python and Lean differ. Read the
  real code on that path: either the model describes it wrongly (fix the model, regenerate the
  table with `lean --run ActionFloor.lean > table.json` in the folder) or the code changed (go
  to Update).
- **`table.json` is stale.** Regenerate it as above, and run the test.

## Update it

1. Read the change against the model's functions; each names the Python it stands for.
2. Change the model to say what the code now does. Keep each Python condition one Lean condition.
3. Change `kept` only when the floor itself changed on purpose (an ADR says so). Add a break for
   any new condition the code checks.
4. Prove it, regenerate `table.json`, run the test, commit the code, then
   `scripts/formal.py covers --update` and commit the record on its own, so `sync` names a
   commit on the branch.

For drift across many commits, read `.claude/skills/maintain-formal-verification-skill/SKILL.md` and follow it.

## What it leaves out

- Auto Review's own verdict, rules and Ask first: the proof stops where a card is passed on,
  and, for a send, at whether it meets the reviewer. Whether an edit passed on meets it turns on
  its tool and is left out.
- The call before its card (`decide_call`): the command floor, refusals, Mac apps, scope.
- How a card's features are read from its payload (recipients counted, private links matched,
  a button's words): `tests/tools/test_floor.py` and `test_send_floor.py` cover those.
- Stacked execution, Subagents' drafts, a Round's cards and website sends a Subagent reports.
- A calendar entry with more than 10 guests that doesn't notify them runs as an ordinary edit:
  the model counts a calendar change as many people only when it tells them.
