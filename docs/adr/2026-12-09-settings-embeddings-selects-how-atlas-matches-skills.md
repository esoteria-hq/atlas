# Settings › Models › Embeddings selects how self-hosted Atlas matches skills per turn

Status: accepted (2026-12-09).

## Context

Listing all 368 bundled skills in `<agent_skills>` takes ~73K chars (~18.3K tokens, 60% to 71% of
the entire system prompt) on `deepseek-flash` (900K input budget) and ~40.6K chars on `gpt-5.6-luna`.
Prior tests (`docs/adr/2026-11-05-a-skill-list-past-its-budget-cuts-template-and-connector-skills-first.md`)
showed that removing skills from the prompt and relying on `Skill(query=…)` keyword search alone
failed because keyword search matched only about a third of natural requests and a model cannot
search for a skill it does not know exists.

Benchmarks on `evals/skill_picking/` (117 everyday user requests across `quiet` and `busy` setups,
234 evaluations per run) showed two clear facts:

- Listing the 237 Template skills by name only (grouped by category) dropped `deepseek-flash`
  accuracy from 79.1% (185.0/234 mean over 3 runs) to 72.2% (169.0/234), with Template picking
  collapsing from 66.0% to 32.6%.
- Keeping only `CHAT_LOAD_FIRST` rules and connected-app guides in the frozen `<agent_skills>`
  block (~3.2K chars) and attaching the Top-15 semantically matched skills (with full descriptions,
  including connected-app guides in the candidate pool and filtering below a per-model similarity
  floor) as a per-turn `<relevant_skills>` trusted note improved picking while cutting prompt size:
  - On `deepseek-flash` (3 runs each): `passed` rose from 79.1% to 89.6% (+10.5 pp), `first_passed`
    rose from 68.4% to 84.5% (+16.1 pp), total prompt chars dropped 47.9%, and total cost dropped
    18.3%.
  - On `gpt-5.6-luna` (1 run each, 0 errors): baseline 201/234 (85.9%) rose to 207/234 (88.5%,
    `connector-guide` 34/34) with local quantized ONNX `Xenova/bge-base-en-v1.5` (MIT, 110 MB,
    5.4 ms per message on CPU, +209 MB steady RAM) and to 221/234 (94.4%, `connector-guide` 34/34,
    `connector-skill` 34/34, `template` 44/48) with OpenAI `text-embedding-3-small`.
  - On 10 trivial non-skill messages, all arms made 0/10 unnecessary `Skill` calls.

## Decision

Add a self-hosted `Settings › Models › Embeddings` sub-tab (`ModelsEmbeddingsPane.tsx`) mirroring
`Settings › Models › Speech`:

1. **Local ONNX models (`atlas/embedding_models.py`, `atlas/local_embeddings.py`):**
   - `Xenova/bge-base-en-v1.5` (MIT, quantized ONNX, 110 MB) as the recommended local default, and
     `Xenova/bge-small-en-v1.5` (MIT, 34 MB) as the lightweight option.
   - Downloaded on demand into `models/embeddings/<model_id>/` and checked against pinned sizes and
     SHA-256 hashes. `LocalEmbeddingDownloads.start` runs one download task per model (tracked in
     `scripts/check_background_tasks.py`) and `desktop/src/renderer/api/embeddings.ts` polls
     `embeddings.get` every 500 ms while a download runs (registered in `READS_AGAIN` in
     `desktop/lint/config.mjs`).
2. **Cloud providers (`atlas/integrations/cloud_embeddings.py`):**
   - OpenAI (`text-embedding-3-small`, `text-embedding-3-large`, or custom model ID) using the
     user's own `OPENAI_API_KEY`, verified on a short embedding request before saving.
3. **Safe fallback (`atlas/config_embeddings.py`):**
   - When nothing is downloaded or configured (or when explicitly set to `"off"`), Atlas stays on
     the built-in static `<agent_skills>` list unchanged. Hosted profiles are unaffected unless
     explicitly configured.
4. **Vector cache (`atlas/store/skill_embeddings.py`):**
   - Cached per `(model_id, skill_name)` with `content_hash` in SQLite so switching models never
     mixes incompatible vector spaces and only changed skills are re-embedded.
