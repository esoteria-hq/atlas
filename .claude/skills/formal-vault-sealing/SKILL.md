---
name: formal-vault-sealing
description: Check and maintain the Lean 4 formal model of Atlas's Vault startup gate, credentials-folder sealing, and fail-closed memory refusal (`formal/vault_sealing/`).
disable-model-invocation: true
---

# Formal model: Vault sealing

Maintains `formal/vault_sealing/VaultSealing.lean` against `atlas/vault_key_needed.py`, `atlas/integrations/tokens.py`, and `atlas/store/vault.py`.

1. Inspect any change in `covers.json`'s covered functions.
2. Update `formal/vault_sealing/VaultSealing.lean` and its theorems if the policy changed intentionally; never weaken a security theorem.
3. Regenerate `table.json` (`lean --run VaultSealing.lean > table.json`), update `covers.json` (`uv run python scripts/formal.py covers --update vault_sealing`), and verify:
   - `uv run python scripts/formal.py check vault_sealing`
   - `uv run pytest -q tests/store/test_vault_sealing_proof.py`
