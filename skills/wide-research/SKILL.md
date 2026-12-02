---
name: wide-research
description: "Use when the user needs broad parallel research across many independent inputs with a shared output schema."
---

# Wide Research

## Purpose
Coordinate one manager subagent that fans out the same research task across many independent inputs and returns a single normalized result set.

## When to Use
- The task can be split into many independent subtasks (for example, one company/person/topic per input).
- Each subtask should return the same structured fields.
- The user asks for "wide research", "parallel research", or high-volume lookup/screening.

Do not use this workflow for single-item tasks or when subtasks depend on each other.

## Tooling
Atlas can't do this step yet: helpers that start helpers
Use exactly one manager subagent for the overall operation.

Today Atlas starts the helpers itself with `Task`, at most 12 a task and 3 running at once. Until a helper can start its own, assign one helper per input, or per batch when there are more inputs than that, give each the shared output schema, and merge their rows into the manager output yourself.

Helpers have no memory, GetDynamicTools or SendToUser (type widget). They never send, spend or ask the user, and bring drafts back for you to propose with the tool that would send them.

Manager input contract:
- `operation_brief`: one concise sentence.
- `inputs`: one independent item per element.
- `output_schema`: required fields and allowed types.
- `worker_prompt_template`: per-input instructions.
- `completion_format`: exact JSON object shape for the manager's final response.

Manager output contract:
- `total`
- `success_count`
- `failure_count`
- `results`
- `failures`
- `notes`

## Operating Rules
1. Deduplicate and normalize the input list before spawning the manager.
2. Keep the output schema minimal and explicit; avoid optional or free-form fields unless the user asked for them.
Atlas can't do this step yet: helpers that start helpers
3. Use one manager coordinator for one user goal; do not fan out multiple sibling root-level subagents.
Atlas can't do this step yet: helpers that start helpers
4. Instruct the manager to assign one worker per input and keep each worker scoped to its own item.
5. If completeness matters and some inputs fail, retry only the failed inputs, once, when feasible.
6. Reply to the user immediately that wide research has started; do not block on completion.
7. In the final user-facing output, always report coverage (`success_count/total`) and unresolved gaps.

## Lane briefs, receipts and synthesis

Every helper's brief carries:
- Lane name and one-sentence job
- Exact inputs and exclusions
- Required fields and output format
- Source and freshness requirements
- Stop conditions and maximum breadth
- What counts as Done, Partial, Blocked, or Nothing found

Each helper returns a compact receipt:

Lane | Status | Coverage | Key findings | Unknowns/conflicts | Sources

When merging:
- Normalize entities and dates before merging.
- Deduplicate repeated events, people, records, and claims across lanes.
- Prefer the user's system of record; keep conflicting values visible with timestamps.
- A failed lane makes the result Partial, not falsely complete.
- Nothing found is a valid lane result and must not be padded with guesses.

## Available connectors

- This skill uses native tools and does not require an account connector.

- Use `GetDynamicTools` to find other connectors and `Skill` to find related skills.

- If nothing here fits, offer an app on the Connectors page with `AskToConnect`; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill).
