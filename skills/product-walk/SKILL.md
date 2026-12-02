---
name: product-walk
description: "Use to walk the user's own product as a new user would, in a QA test account: the first baseline map of every surface, and the daily walk of every surface plus change signals, checking what shipped, what disappeared and what broke. Non-destructive only."
---

# product-walk

The walk of the user's product in my test account. Used for "walk the product", and by a morning walk routine the user set up. Non-destructive only.

Run every `qa.py <command> <arguments>` below with RunSkillHelper: name product-walk, entrypoint scripts/qa.sh, and the command and its arguments as arguments. scripts/qa.sh runs scripts/qa.py with its state in ~/startup-qa on the cloud computer, so the settings, surface map, findings and decisions carry from one walk to the next.

## Baseline, the first walk

The check in qa-test-account first. qa.py walk, then map the product in my own browser: each nav item, page, and main feature a user reaches in two clicks, plus settings. For each: qa.py surface "<name>" --where "<url or click path>" --expect "<what a user should see>", with a shot. Aim for 10 to 30. Then qa.py rundown to close it (don't send its message), show the map in 3 lines, and ask what's missing.

## Daily walk

1. The check in qa-test-account. Then qa.py walk prints the run folder, the surfaces to check, and open bugs to recheck.
2. Change signals since the last walk: merged PRs, Linear issues moved to done, new changelog entries. Each names something that should be live now. Check those first.
3. Visit each surface in my own browser: look, click through, open and cancel. qa.py check <id> ok, missing, or broken --note "<what you saw>" --shot <path>. qa.py browser errors after each page, console errors are evidence. Something new: qa.py surface ... --new.
4. Recheck each open bug's repro. Works now: qa.py fixed <id>.
5. Shots: Screenshot, then qa.py shot <path> <what it shows>.
6. Then product-rundown.
Asked "is X live?" any time: check that surface now in my browser and answer with a shot.

## Never

Submit, send, pay, invite, delete, publish, or change settings, even in the test account, unless the user approved that exact check.
