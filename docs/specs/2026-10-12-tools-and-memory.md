# Tool discovery and current user memory

The approved scope is in [.scratch/tool-discovery/spec.md](../../.scratch/tool-discovery/spec.md)
and [.scratch/memory-preferences/spec.md](../../.scratch/memory-preferences/spec.md).

New chat, Compose, routine/event and permitted child sessions expose common tools plus
`tool_search`, `tool_describe` and `tool_call`. Search returns up to 15 compact lexical matches;
describe returns the exact pinned schema and current connection/configuration information.
The generic call accepts one concrete name and argument object. It validates the concrete schema,
then uses the ordinary dispatch path for current configuration, scope, protected actions, waits,
Stop, retained results and save-before-act receipts. Live and reloaded Tool steps name the concrete
operation. Connector action searches and skill loading remain separate.

The complete permitted catalog is version 1 and stored in `frozen_texts` through
`sessions.tool_catalog_hash`, separately from the unchanged model-facing definitions.
Children are filtered before discovery is assembled, including when their inherited
definitions contain the bridge. Legacy sessions without
a catalog retain direct definitions. Search never grants access. Unsupported capabilities may use
an in-scope fallback; reconnect/access failures require their stated recovery rather than a silent
browser substitution. Provider retries remain bounded by their existing policy.

The eager selection is `atlas/tools/discovery.py:EAGER`: user questions and protected handoff,
memory, checklists and source/history reads, skill discovery/view, common Rolodex and email reads,
email drafts, helper coordination, file/web reads, projects and artifact publication. All other
eligible definitions are deferred. Optional tools still require the existing configuration.
For a restricted execution with no deferred tools, the direct array suffices.

USER.md holds identity and lasting work/communication preferences, capped at 4,000 characters
including delimiters. MEMORY.md remains 2,200 characters for world facts. Existing scans, atomic
file replacements, batches and bounded foreground consolidation are retained. Explicit lasting
corrections replace old facts; forgetting removes them. One-off directions and temporary task facts
do not persist. Current user directions outrank standing preferences, which outrank inferred
Your voice; style does not change exact identifiers, quotations or required structured output.

Each request takes a consistent sanitized snapshot. Only changed stores are sent as bounded,
request-only data, including EMPTY markers when the last entry is removed. Successful writes
appear on the next model call in ongoing/reused/restarted sessions; compression rebases the
snapshot. Legacy prompts receive the memory-specific policy through this transient context.
Unreadable memory is reported as unavailable rather than silently treated as empty.
Background review retains its tenth-message interval and 16-call ceiling, remains add-only,
and stops on full memory or a changed review revision.

Current reference context is separated from developer authority: Memory and skill deltas and
source-derived Task state arrive as explicitly labelled evidence before the trusted Task note.
All model-visible tool results carry engine-owned source metadata independent of payload claims,
including saved-result reads and errors. The main instructions include mandatory trust and
credential policy independently of editable personality; this does not turn prompt wording into
an execution boundary or implement model-name confidentiality.

Deterministic API tests establish execution, storage and request correctness. Real-model
recognition/recall and eager/deferred behavior are measured separately by
[the bounded evaluator](../../evals/tools-and-memory/README.md); its recorded status and limitations
must accompany any behavioral claim. No new Log/Notes store, broader personality rewrite,
renderer contract or import boundary is introduced. The discovery code is original, following
Hermes's progressive-disclosure pattern; existing copied memory code remains credited in
THIRD_PARTY_NOTICES.md.
