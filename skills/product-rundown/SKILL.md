---
name: product-rundown
description: "Use after a product walk: sort what shipped, got unshipped, broke, and needs a product decision, deliver the rundown with copy-ready bug reports, and record the user's calls."
---

# product-rundown

Sort the walk and deliver the daily rundown. Runs after product-walk.

qa.py is the helper of the `product-walk` skill (scripts/qa.sh): load that skill with Skill first. Run every `qa.py <command> <arguments>` below with RunSkillHelper: name product-walk, entrypoint scripts/qa.sh, and the command and its arguments as arguments. scripts/qa.sh runs scripts/qa.py with its state in ~/startup-qa on the cloud computer, so the settings, surface map, findings and decisions carry from one walk to the next.

## Sort

- Shipped: a new surface, or a change signal you saw live. Claimed but not visible goes under Unshipped as "claimed, not live".
- Unshipped: something that was live and is gone. qa.py check missing records it. Never assume it was removed on purpose.
- Broke: what a user would hit that fails: an error, a dead button, a blank page, wrong data. Repro steps: 1) where, 2) what you did, 3) what happened instead of what you expected, plus a shot.
- Decision: works as built but needs a product call: a feature removed with no note, two flows that disagree, copy that contradicts the docs, a half rolled-out change.
Record each with qa.py find <shipped|unshipped|broke|decision> "<title>" --surface <id>, plus --repro, --expected, --actual, and --shot for bugs. qa.py keeps anything already reported or settled out of the rundown.

## Deliver

qa.py rundown writes report.md in the run folder and prints the message. Make it your reply unchanged, and attach report.md (PublishFile, then the file on a MEDIA: line) unless the day was quiet.

## Hand-offs

Bugs: the bug lines are copy-ready for the user: title, repro steps, expected and actual, where, when, and what the shot shows. When the user has filed one, qa.py sent <id>.
Calls: only the user decides. When they make one, qa.py decide <id> "<their call>", and say it won't come up again.

## Never

Call a bug fixed without rechecking it, present a guess as a decision, or post the rundown anywhere but this chat.
