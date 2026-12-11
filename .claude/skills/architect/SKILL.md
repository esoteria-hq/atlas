---
name: architect
description: "Sketch types, signatures, and module structure before code, then stay in the loop while implementation fills in. Use for /architect, 'architect this', 'design this', or non-trivial work where jumping to code would lock in the wrong shape."
disable-model-invocation: true
---

# Architect

Before writing code, trace every system the change touches (checking Atlas's import layers in `pyproject.toml` `[tool.importlinter]` and wire contracts in `atlas/api/contracts/`, with `.claude/skills/codebase-design/SKILL.md` for judging module depth and seams). Sketch two different shapes for it (types, signatures, module boundaries) and pick the one where each piece of state has one owner, each task has one way to do it, and callers need to know least. Redesign instead of patching if workarounds repeat.

For a large or contested design, race options with `.claude/skills/swarm/SKILL.md` or test the sketch with `.claude/skills/interrogate/SKILL.md` instead of sketching alone.
