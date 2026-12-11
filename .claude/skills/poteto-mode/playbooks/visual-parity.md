### Visual parity

**You own pixel-exact equivalence. The baseline is the spec. You do not touch it.** Equivalence is verified by image diff, not by eye.

1. Establish the baseline first, before any migration: a visual regression harness using `.claude/skills/verify-atlas/SKILL.md` that screenshots the current component across its states, plus the target when matching two implementations. No baseline, no parity claim. A blocking prerequisite, not a follow-up.
2. Anti-shortcut clauses, stated and held: no harness modifications, no baseline tampering, no component restructuring to make a diff pass. If the baseline looks wrong, stop and ask, don't edit it.
3. Migrate one component at a time. Parallelize across worktrees, one owner per component (read `.claude/skills/principle-separate-before-serializing-shared-state/SKILL.md`). Shared primitives migrate first as a blocking phase.
4. Verify each component against its baseline via image diff on the matching surface with `verify-atlas`. A nonzero diff is a fail. Investigate the pixel delta and repeat until the diff is zero.
5. **Hand-off** (poteto-mode).

**Reply:** components migrated, the diff result for each, the baseline harness location, what's left.
