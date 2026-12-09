---
name: formal-vault-access
description: Check and maintain the Lean 4 formal model of Atlas's model-facing Vault tool authorization and secret non-disclosure policy (`formal/vault_access/`).
disable-model-invocation: true
---

# Formal model: Vault access

Maintains `formal/vault_access/VaultAccess.lean` against `atlas/tools/vault.py`, `atlas/store/vault.py`, and `atlas/vault_entries.py`.

1. Inspect any change in `covers.json`'s covered functions.
2. Update `formal/vault_access/VaultAccess.lean` and its theorems if the policy changed intentionally; never weaken a security theorem.
3. Regenerate `table.json` (`lean --run VaultAccess.lean > table.json`), update `covers.json` (`uv run python scripts/formal.py covers --update vault_access`), and verify:
   - `uv run python scripts/formal.py check vault_access`
   - `uv run pytest -q tests/tools/test_vault_access_proof.py`
