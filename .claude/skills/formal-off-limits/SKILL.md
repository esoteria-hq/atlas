---
name: formal-off-limits
description: "Check a change to the local files off-limits boundary (`atlas/devices/local_folders.py` and `atlas/api/engine_file_reach.py`) against the Lean proof in `formal/off_limits`. Use when `scripts/formal.py covers` names it or when changing how secret paths, mounted documents, or symlink resolution are guarded."
disable-model-invocation: true
---

# The off-limits file boundary proof

`formal/off_limits/OffLimits.lean` describes, in Lean 4, how Atlas decides whether a local file path is off-limits (`atlas/devices/local_folders.py` `OffLimits.__call__`) and whether `atlas/api/engine_file_reach.py` `resolve` may open it.

Lean proves five theorems over all boolean combinations:
- `secretNameAlwaysOffLimits`: secret filenames (`.env`, `id_rsa`, `*.pem`, `*.p12`, `*.pfx`) are always off-limits, even inside mounted documents.
- `belowSecretAlwaysOffLimits`: paths below secret places (`.ssh`, `.aws`, `.gnupg`, etc.) are always off-limits, even inside mounted documents.
- `rootAlwaysOffLimits`: paths inside off-limits roots or their symlink targets are always off-limits, even inside mounted documents.
- `atlasHomeOutsideMountedOffLimits`: files inside `atlas_home` outside `mounted` are always off-limits.
- `resolveNeverExposesOffLimits`: `resolve` never exposes an off-limits named path, an off-limits symlink target, or an off-limits root.

`main` prints `table.json` (all 32 `PathFacts` combinations). `tests/devices/test_off_limits_proof.py` constructs concrete filesystem paths for every row and asserts real Python `OffLimits.__call__` matches Lean on every case.

## Run it

```
uv run python scripts/formal.py check off_limits
scripts/test.sh tests/devices/test_off_limits_proof.py
```

## Update it

1. Update `OffLimits.lean` to match the Python predicate and keep every condition 1:1.
2. Regenerate `table.json` with Lean (`lean --run OffLimits.lean > table.json`), run `scripts/formal.py check off_limits` and `tests/devices/test_off_limits_proof.py`.
3. Refresh `covers.json` with `uv run python scripts/formal.py covers --update`.
