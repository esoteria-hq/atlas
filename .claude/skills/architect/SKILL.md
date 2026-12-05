---
name: architect
description: Settle the caller's usage, types, signatures and module shape before writing code that crosses a function boundary, from two or more competing sketches, then implement against the chosen one.
disable-model-invocation: true
---

# Architect

Sketch types, signatures and module boundaries with `NotImplementedError` bodies and pseudocode.
Build the sketch from competing candidates, then fill in code against the chosen one.
`.claude/skills/codebase-design/SKILL.md` holds the vocabulary for judging a module (depth, seams, interface).

Open a todo list with one entry per phase: Ground, Sketch, Agree, Implement, Scrap.

## Phase A: Ground

Build a real mental model of every part the new code touches. Read `.claude/skills/how/SKILL.md` and follow
it over that code;
naming a file isn't grounding. If the design moves ownership or layering, also read
`.claude/skills/why/SKILL.md` and follow it on the existing shape so its reasons become constraints, not guesses. Check the boundaries
Atlas enforces: the import layers in `pyproject.toml` (`[tool.importlinter]`) and the wire
contracts in `atlas/api/contracts/`.

Skip Phase A only for greenfield work with nothing around it to fit.

## Phase B: Sketch

Design it twice. Spawn at least two `general-purpose` runners in one message, each with the task,
the Phase A findings, its own folder in the scratchpad to write to, and
[`references/runner-prompt.md`](references/runner-prompt.md) as its brief. Ask for whole-shape
alternatives, not point fixes inside one shape: give each runner a different starting stance when
they would otherwise converge (for example, one owns the state in a single module, one splits it by
actor).

Before reading them, write 3 to 6 concrete criteria for this task to judge them by. Then:

1. **Screen** every candidate against [`references/design-red-flags.md`](references/design-red-flags.md).
   Assume the next contributor is an agent that sees only the files it opened, copies the nearest
   example and takes the shortest path that compiles. Prefer the design where a change that looks
   right from one file is right for the whole repo.
2. **Pick a base**: read every candidate end to end and score each criterion, not on overall feel.
   Prefer the design that hides more behind a smaller, simpler interface; when tied, the cleaner
   boundary or smaller API (**laziness-protocol**).
3. **Graft**: walk each losing candidate once for what is worth porting, usually one or two things,
   and fold each in by hand so the result stays one coherent design. If the candidates converge,
   that is strong agreement: ship the shared shape. If they diverge wildly, the task was
   under-specified: reframe and run again.

The result is one design package, with the rationale shaped per
[`references/rationale-template.md`](references/rationale-template.md).

## Phase C: Agree (only when asked)

By default, go straight to implementation. When the developer asks for a checkpoint ("stop and
show me first"), show the design and wait. Either way the sketch can land as its own commit
(**foundational-thinking**, scaffold first). For adversarial pressure before implementing, read
`.claude/skills/interrogate/SKILL.md` and follow it on the sketch. If the developer pushes back on the shape, treat it as
Phase A evidence: re-ground and redo Phase B before writing more code.

## Phase D: Implement against the sketch

Replace the stubs with code. The sketch is the contract: a deviation is a signal to surface, not
friction to absorb. If a function needs a parameter the sketch didn't plan, ask whether the sketch
was wrong, the requirement was missed, or the implementation is overreaching.

## Phase E: Scrap when the architecture is wrong

If implementation keeps producing friction the sketch can't absorb, throw the sketch out
(**redesign-from-first-principles**). The signal is a pattern, not one instance:

- The same workaround showing up across unrelated code.
- Several unrelated edge cases that each need a special branch.
- Types that need escape hatches (`Any`, casts, optional fields always set in practice).
- The "we need a lock" reflex where the sketch said the state wasn't shared.
- Callers having to know the abstraction's internal rules to use it.
- Two or more Phase D deviations of the same shape.

A few edge cases don't condemn a design; complexity in the data is not complexity in the design.
To scrap: read `.claude/skills/how/SKILL.md` and follow it over what's built, redesign as if the new constraints were there from day
one, subtract first (**subtract-before-you-add**: the new sketch is smaller before it grows), and
return to Phase B.

## Outputs

The caller's usage first, the type sketch derived from it: one file of new types and signatures
for a small change, a module map plus types for larger work. The rationale ships beside it.
