# Feature

**You own the design. Plan, review, verify.**

1. **Ground it.** Read the area's `AGENTS.md`, the spec or ticket, and the code it extends. Run
   `how` over the area it touches.
2. **Name the shape.** Name the data shape and its organizing structure before any logic ("Model
   the domain in data", `CODING_STANDARDS.md`): a state machine over booleans kept in sync, a
   table over a growing `if` chain, a typed model over a shape assumed in several files. If the
   change crosses a function boundary, run `architect`.
3. **Write the throughput checkpoint** as four todo items. One that doesn't apply keeps its item
   as `n/a: <reason>`:
   - **Blocking first steps.** What must land before anything can run in parallel.
   - **Independent workstreams.** Disjoint files, services or layers that can run side by side.
     Shared writes run one after another.
   - **Shared mutable state.** Split it first ("Separate shared state before locking it",
     `CODING_STANDARDS.md`); lock only for a real invariant.
   - **Smallest safe decomposition.** If one worker is best, say why.
4. **Build it test-first** (the `tdd` skill), in small units, each checked and committed before
   the next (**sequence-verifiable-units**). Code-coupled work stays with one owner; fan out only
   slices that produce independent results. When the implementation admits several valid shapes,
   race them with the `swarm` skill and pick one by a stated rubric. Surgical edits; keep comments
   to the rare why the code can't say.
5. **Prove it** per poteto-mode's Proof in Atlas. "Inconclusive" or the wrong path is not a pass:
   say so.
6. **If the design is contested**, run `interrogate` and fix what it proves.
7. **Order the commits** so the history reads as an argument: scaffold, then behaviour, then
   follow-on cleanup.
8. **Hand-off** (poteto-mode).

**Reply:** what you built, what you chose and why, the throughput checkpoint, the proof with run
ids, and open decisions.
