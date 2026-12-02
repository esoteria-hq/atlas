# Task checkpoints preserve authorized work

Status: accepted; implemented by the compaction-continuity tickets.

Long Atlas tasks must retain their objective across history compression, delegation and restart,
so current authenticated Task instructions and durable tool outcomes remain authoritative while
summaries and Task checkpoints provide scoped historical context and progress. An unfinished Task
checkpoints after its configured 90 main-model-call quantum and fairly requeues under the same
identity, with owner/epoch and Stop fences, rather than requiring manual Continue or delivering
the checkpoint as a final answer. Checkpoints update progress quietly; completion, required input
and established blockers including stalled work remain notification boundaries.

This extends in-place history compression without changing Session or message identities. The
reference-only frame must not erase an existing authorized objective, and a newer Task's rewrite
must preserve valid context for older resumable Tasks. It retains the existing scheduler and
journal rather than adding a separate workflow system; compression and scheduling are separate
boundaries, and summaries never grant authority or justify replaying uncertain effects.

Implementation scope and defaults: `.scratch/compaction-continuity/spec.md`; current behavior:
`docs/specs/2026-10-11-atlas-compaction-continuity.md`. Compression coverage, retained source IDs,
checkpoint generations and retry/progress evidence live in the existing profile database. Read-only
Compose session resume/replay and submit cursors restore eventual delivery after disconnect without
making Compose a chat submission/editing surface. Tool-using children retain the internal bounded
source reader within parent permissions; explicitly tool-free children remain tool-free.
