---
name: formal-forget-hold
description: Check and maintain the Lean 4 formal model of Atlas's memory forgetting fail-closed hold and atomic purge policy (`formal/forget_hold/`).
disable-model-invocation: true
---

# Formal model: Forget hold

Maintains `formal/forget_hold/ForgetHold.lean` against `atlas/memory/forget.py`.

1. Inspect any change in `covers.json`'s covered functions.
2. Update `formal/forget_hold/ForgetHold.lean` and its theorems if the policy changed intentionally; never weaken a security theorem.
3. Regenerate `table.json` (`lean --run ForgetHold.lean > table.json`), update `covers.json` (`uv run python scripts/formal.py covers --update forget_hold`), and verify:
   - `uv run python scripts/formal.py check forget_hold`
   - `uv run pytest -q tests/memory/test_forget_hold_proof.py`
