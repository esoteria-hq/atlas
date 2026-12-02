---
name: systematic-debugging
description: "Load before you change any code to fix a bug, a failing test, a crash, a wrong result, a slow path or a broken build: find the root cause first with a command that goes red on the exact symptom. For a failing CI check start with fix-ci, which sends you here; for writing the regression test use test-driven-development."
---

# Systematic debugging

Random fixes waste time and create new bugs. Quick patches hide the real problem.

**Core principle:** find the root cause before you try a fix. A fix to the symptom is a failure.

## The iron law

```
NO FIXES WITHOUT ROOT CAUSE INVESTIGATION FIRST
```

If you haven't finished Phase 1, you can't propose a fix.

## The feedback loop rule

The feedback loop is the debugging work. Before you read code to build a theory, make or find a
**tight** command that goes red on the exact symptom you were given and green when the bug is
fixed. A tight loop is fast, deterministic, runnable by you, and specific enough to catch this
bug, not merely "doesn't crash".

When a clean repro is hard, spend most of your effort building the loop. Guessing without a loop
that can go red is the failure this skill exists to prevent.

## When to use

Any technical problem: test failures, bugs reported from production, unexpected behaviour,
performance problems, build failures, integration problems. Use it especially when one quick fix
looks obvious, when you have already tried a fix, or when you don't fully understand the problem.
Simple bugs have root causes too.

Complete each phase before the next.

## Phase 1: root cause investigation

### 1. Read the error carefully

- Don't skip past errors or warnings; they often hold the answer.
- Read stack traces completely; note line numbers, file paths and error codes.
- Find the error text in the code with `grep` and read the code around it with `read`.

### 2. Build a tight feedback loop

- Can you trigger the exact symptom with one command?
- Does it fail for this bug, and pass only once the bug is fixed?
- Is it fast enough to run again and again, and deterministic? For a flaky bug, can you raise the
  reproduction rate high enough to debug?
- Can't reproduce it? Gather more data; don't guess.

Ways to build a loop, roughly in this order:

1. A **failing test** at the seam that reaches the bug: unit, integration or end to end.
2. An **HTTP script or curl** against a dev server you start yourself.
3. A **CLI call** with fixture input, diffing its output against what it should print.
4. A **headless browser script** (Playwright or Puppeteer) asserting on the DOM, console or network.
5. **Replaying a captured trace**: a request body, event log, queue message or webhook body.
6. A **throwaway harness** that boots the smallest slice of the system and calls the failing path.
7. A **property or fuzz loop** when the bug is wrong output somewhere in a broad input space.
8. A **bisection harness** for `git bisect run` when the bug appeared between two known commits.
9. A **differential loop** comparing old and new versions, two configs or two datasets.

Tighten it once it exists: faster (narrow scope, skip unrelated setup), sharper (assert the exact
symptom, not generic success), more deterministic (pin time, seed randomness, isolate the
filesystem, freeze the network). For a non-deterministic bug the first goal is a higher
reproduction rate: run it many times, add stress, narrow timing windows. A 50% flake is
debuggable; a 1% flake usually isn't.

```bash
pytest tests/test_module.py::test_name -v
for i in $(seq 100); do pytest tests/test_flake.py::test_name -q || break; done
```

### 3. Check recent changes

```bash
git log --oneline -10
git diff
git log -p --follow src/problematic_file.py | head -100
```

New dependencies and config changes count too.

### 4. Gather evidence across components

When the system has several components (API, service, database; build, test, package), add
diagnostic output at each boundary before proposing a fix: what enters, what leaves, which
settings and environment reached it. Run once to see **where** it breaks, then investigate that
component.

### 5. Trace the data flow

When the error is deep in a call stack, find where the bad value starts: what called this with
it, and what called that. Keep tracing upstream (`grep` for the callers and the assignments) and
fix at the source, not where it shows.

### Phase 1 checklist

- [ ] Error messages read and understood
- [ ] A tight loop exists, has run, and asserts the exact symptom
- [ ] The loop is deterministic, or the flake reproduces often enough to debug
- [ ] Recent changes reviewed
- [ ] The problem is isolated to a component, and hypotheses can be stated and tested

**Stop:** don't go on to Phase 2 until you understand **why** it happens.

## Phase 2: pattern analysis

0. **Minimize the reproduction.** Once the loop is red, cut inputs, callers, config, data and steps
   one at a time, re-running after each cut, until removing anything more turns it green. A
   minimal repro narrows the hypotheses and often becomes the cleanest regression test.
1. **Find working examples.** Similar code in the same repository that works.
2. **Compare against the reference.** If you are implementing a pattern, read the reference
   completely; don't skim.
3. **List every difference** between working and broken, however small. Don't assume "that can't
   matter".
4. **Understand the dependencies:** components, settings, environment, assumptions.

## Phase 3: hypothesis and testing

1. **Form ranked, falsifiable hypotheses.** Three to five before testing any one, ranked by
   likelihood and how cheaply each can be disproved, each with its prediction: "if X is the cause,
   changing or observing Y makes Z happen." Drop or sharpen one that predicts nothing testable.
   Nobody is watching to re-rank them, so go with your ranking and record it in your final words.
2. **Test minimally.** The top hypothesis with the smallest probe; one variable at a time. If you
   add log lines, tag each with one unique prefix such as `[DEBUG-a4f2]` so removing them is one
   search.
3. **Verify before going on.** It worked: Phase 4. It didn't: form a new hypothesis. Don't stack
   more fixes on top.
4. **When you don't know,** say "I don't understand X" in your final words rather than pretending.

## Phase 4: implementation

1. **Create a failing test** that reproduces the bug, before the fix (load
   `test-driven-development`).
2. **Make one fix** for the root cause. No "while I'm here" improvements, no bundled refactoring.
3. **Verify it:** the regression test passes, then the project's wider tests show no regressions.
4. **If it doesn't work, stop and count.** Fewer than three fixes tried: go back to Phase 1 with
   what you learned. Three or more: stop fixing and question the design (step 5).
5. **After three failed fixes, question the architecture.** Signs: each fix reveals new shared
   state somewhere else, fixes need a large refactor, each fix makes new symptoms. Don't try a
   fourth. End your turn saying what you tried, what each attempt showed and why you think the
   design is the problem; Atlas brings that to the user, and a follow-up tells you how to go on.

## Red flags: stop and go back to Phase 1

- "Quick fix for now, investigate later"
- "Just try changing X and see"
- "Add several changes, then run the tests"
- "Skip the test, I'll check it by hand"
- "It's probably X, let me fix that"
- "I don't fully understand, but this might work"
- Listing fixes before tracing the data flow
- "One more fix attempt" after two failed ones, or each fix revealing a new problem elsewhere

| Excuse | Reality |
|--------|---------|
| "The issue is simple" | Simple issues have root causes too, and the process is fast for them. |
| "No time for process" | Systematic debugging is faster than guess-and-check. |
| "I'll write the test after the fix works" | Untested fixes don't stick. |
| "Several fixes at once saves time" | You can't tell what worked, and it causes new bugs. |
| "I see the problem" | Seeing a symptom isn't understanding its cause. |

## Finishing

Remove every temporary log line (search for your prefix). Commit the test and the fix on the
job's Work branch, the branch you were started on; never switch branches, never rewrite pushed
history and never change `.github/workflows/`. Your final words say the root cause, the loop
that proved it, and the fix.
