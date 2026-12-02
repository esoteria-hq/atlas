---
name: enterprise-ac-fail-gate
description: "When the user wants a pass-or-fail QA check of the live site after a merge or deploy (\"check prod after this merges\", \"run the acceptance checks on the live site\", \"did the deploy work\"), read this first: turn a binding PRD cut into a canonical acceptance pack, run it on the live deploy with BLOCK and WARN severity, and report PASS, FAIL or BLOCKED, also as a routine on every merge. Checking a change before it merges is test-before-merge's; writing the cut is enterprise-binding-prd-cut's."
---

# Enterprise AC fail-gate

For staff and senior ICs. Complements whoever supervises the coding jobs; this seat owns **pass/fail on the live surface**, not coding. PM / Eng / Chief are roles the user names (people, or Atlas's own coding jobs for Eng), not a fixed org.

## Goal

A dated PM cut becomes a **canonical AC pack**. Every deploy re-runs the same pack. BLOCK failures stop "green." WARN never upgrades a ship.

## Severity

**BLOCK** (fail the ship / hard handoff to Eng):

- Core user outcome missing (e.g. multi-entity extract from one input).
- Primary visualization missing (map/list/board empty when data exists).
- Share / public read path broken for a logged-out viewer.
- Unresolved ambiguity left on a shared artifact.
- Persist/env failure that makes the public path 404 across instances.

**WARN** — polish, copy, non-blocking UX. Record and continue.

## Do now

1. **Lock to cut** — if there is no binding PM cut: STATUS BLOCKED; ask the owner for a binding cut; do not invent ACs. Refuse builds started before the live PM cut. If cut is ambiguous, ask the PM role.
2. **Canonical pack** — one checklist file or section: AC id, steps, expected, severity. Version it to the cut date. Path comes from the owner: a file in the Project selected for this work (often `qa/CANONICAL-AC-PACK.md`). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it.
3. **Golden fixtures** — 3–5 fixed inputs with expected counts/outcomes. Reuse every run. Fill the owner's fixtures path (often `qa/fixtures.json` in that Project; empty `fixtures: []` is a pack defect). Do not rotate mid-compare.
4. **Run on Production** (or the named Preview SHA Eng claimed). Exercise share/public as logged-out. Run it in the cloud computer's browser, signing in with a Vault login (the `sign-in` skill), never a password sent in a message.
5. **Report** — `run-YYYY-MM-DD-<slug>.md` with SHA, each AC PASS/FAIL, repro URL, sample public link on full PASS.
6. **Handoff** — FAIL → Eng role + Chief role with SHA + AC id + repro. To a person it goes as a message through its review card (DraftExternalMessage); a fix goes to a coding job only when the user asked for one. PASS after a prior FAIL → one line. Unchanged PASS → stay quiet if on a routine.

## Swarmable STATUS contract

Every run (and every Eng completion claim QA consumes) uses exactly:

`STATUS: PASS | FAIL | BLOCKED`

| Status | Meaning |
|--------|---------|
| PASS | Checks executed; product meets AC; evidence attached |
| FAIL | Checks executed; product wrong (multi-entity drop, empty viz when data exists, share logged-out fail, fabricate, persist 404) |
| BLOCKED | Could not judge (missing secrets/password from the password owner, provider down, no binding cut, surface not named). **≠ soft FAIL** |

Soft-pass forbidden. Eng CI CLEAN ≠ AC PASS.

## Report header (every `run-YYYY-MM-DD-<slug>.md`)

```
Deploy under test: <Production|Preview> <url>
SHA claimed by Eng: <sha|unknown>
SHA verified how: <deploy host UI | Eng message | UNVERIFIED>
Cut: <path or date>
AC_IDS: …
password_confirmed: <YYYY-MM-DD|n/a>   # never the secret
```

**UNVERIFIED rule:** may still run, but cannot declare green for ship — severity at least WARN, or **BLOCK** if Eng asked for ship sign-off.

## Eng ≠ QA

Complements Eng / Eng Lead. Eng CI CLEAN ≠ AC PASS. Never accept Eng transcript or PR proof as substitute for this pack on live deploy.

## YAML footer

Append to every `run-*.md`:

```yaml
---
verdict: PASS|FAIL
sha: <sha|unverified>
block_failed: []
warn_failed: []
share_sample: <url|null>
fixtures_cut: <cut-date>
---
```

## Handoff templates

**FAIL → Eng + Chief roles:**

```
STATUS: FAIL
SHA: <sha|unverified>
AC: <id>
Repro: <steps>
Evidence: <shot path and/or public share URL>
```

**PASS after prior FAIL (one line):**

```
STATUS: PASS — prior FAIL on <AC> cleared @ SHA <sha>. Share sample: <url>
```

**Unchanged PASS (routine):** stay quiet.

## Heal / skip prohibition

Never edit an AC expected result to make a run green. Never skip a BLOCK item. Locator break → FAIL harness → Eng; do not silently retarget.

## Refuse

- Writing product code or opening coding jobs.
- Soft-passing BLOCK items.
- Rewriting product scope (PM owns cuts).
- Inventing credentials or ACs.

## Routines

Prefer a post-deploy or post-SHA routine. Stay quiet when nothing changed.

### After each merge

Save it as a github routine on the watched product repo (UpdateRoutine action create with a github trigger: that Repository, events ["pr-merged"]; the `writing-routines` skill). Each run:

1. If there is no binding PM cut: STATUS BLOCKED, and ask the owner for a binding cut. Do not invent ACs.
2. Confirm the live PM cut still matches the canonical AC pack. If the cut is ambiguous, ask the PM role; do not invent ACs.
3. Verify Production (or Eng-named Preview) SHA via the deploy host. Mark SHA UNVERIFIED if you cannot confirm.
4. The login comes from the Vault; when it isn't there or isn't freshly confirmed, ask the named password owner to save it there. Never invent credentials.
5. Run the BLOCK suite from the owner's canonical pack path using their fixtures path. Exercise logged-out / public share.
6. Write run-YYYY-MM-DD-<slug>.md with report header + YAML footer. STATUS must be exactly PASS | FAIL | BLOCKED.
7. On FAIL: hand off to the Eng role + Chief role with STATUS FAIL, SHA, AC id, repro, evidence. On PASS after a prior FAIL: one line with share sample. On unchanged PASS: stay quiet, and do not message the owner.

Never soft-pass BLOCK. Never heal or skip expected results. Do not write product code or open coding jobs.

## Setup

Fixtures, deploy URL, who holds the PM, Eng and Chief roles, and where credentials live are the user's to give: ask for what's missing, one question at a time, and keep the answers in memory (UpdateMemory) and the pack and fixtures in the Project. Keep severity rules and handoff shape.
