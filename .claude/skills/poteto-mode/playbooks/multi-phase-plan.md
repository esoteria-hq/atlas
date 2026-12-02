# Multi-phase plan

**You own the plan, not the code.** The plan is the deliverable: a spec and one ticket per PR
that an owner can build box by box and the developer can audit from the evidence. Don't
implement.

1. **Skip the plan** when the change is one or two files with an obvious approach. Say so and stop.
2. **Settle open questions by prototype** before you write (`prototype.md`). Keep each one's
   scratch path and evidence for the spec. Ask the developer only a product or preference call no
   run can settle, with options and your recommendation (**never-block-on-the-human**).
3. **Explore in subagents** (**guard-the-context-window**): read-only `Explore` agents that each
   return file pointers, conventions, test commands and entry points, not dumps.
4. **Write the spec** with the `to-spec` skill, in `.scratch/<feature>/spec.md`
   (`docs/agents/issue-tracker.md`). It says what changes for the user, the rule the work
   enforces, the alternatives rejected and why, and the risks.
5. **Break it into tickets** with the `to-tickets` skill, one per PR, each a change with its own
   evidence (**sequence-verifiable-units**) and its blocking edges. Each ticket names its files,
   what the user sees when it works, its test, and its `verify-atlas` cases with what passes each;
   a ticket with nothing to drive says why.
6. **Hand back.** Give the spec path and the tickets in order, then stop. Building starts on the
   developer's go: "full send" or "full stop" with the tickets as its list.

**Reply:** the spec path, the tickets with their order and blockers, what the prototypes proved
and what stays unproven.
