---
name: formal-terminal-sandbox
description: Check and maintain the Lean 4 formal model of the cloud computer terminal sandbox isolation policy (`formal/terminal_sandbox/`).
disable-model-invocation: true
---

# Formal model: Terminal sandbox

Maintains `formal/terminal_sandbox/TerminalSandbox.lean` against `cloud_computer/cloud_computer/terminal_sandbox.py`.

1. Inspect any change in `covers.json`'s covered functions.
2. Update `formal/terminal_sandbox/TerminalSandbox.lean` and its theorems if the policy changed intentionally; never weaken a security theorem.
3. Regenerate `table.json` (`lean --run TerminalSandbox.lean > table.json`), update `covers.json` (`uv run python scripts/formal.py covers --update terminal_sandbox`), and verify:
   - `uv run python scripts/formal.py check terminal_sandbox`
   - `uv --directory cloud_computer run pytest -q tests/test_terminal_sandbox_proof.py`
