---
name: principle-type-system-discipline
description: Apply when designing types, function signatures, config parsers, or API contracts. Make impossible states unrepresentable, brand semantic primitives, parse external data at the boundary, and derive types from authoritative schemas.
disable-model-invocation: true
---

# Type System Discipline

Make the compiler reject impossible states, mismatched primitives, and unhandled variants.

- **Brand semantic primitives.** If two arguments share a primitive type but mean different things, give each its own type. Validate once at creation.
- **External data is untyped until parsed.** JSON, RPC payloads, CLI args, config, environment variables, and database rows go through a parse function at the boundary that returns the typed model.
- **Derive types from authoritative schemas.** When a schema file owns a shape, derive the type from it instead of hand-rolling a parallel one. In Atlas the wire contract is the Pydantic models in `atlas/api/contracts/`, and the desktop's TypeScript types are generated from them; the cloud computer's is `cloud_computer/wire.json`.

For TypeScript syntax, read `.claude/skills/typescript-best-practices/SKILL.md`.
