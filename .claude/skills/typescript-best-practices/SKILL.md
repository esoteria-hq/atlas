---
name: typescript-best-practices
description: TypeScript best practices for the desktop app and the website. Use when reading or editing any .ts or .tsx file.
disable-model-invocation: true
---

# TypeScript best practices

Make the compiler reject impossible states, mismatched values, and unhandled variants. Prefer defining errors and special cases out of existence over adding handlers for them. Read `desktop/AGENTS.md` first for the desktop's layers and boundaries.

Much existing desktop code predates these rules (it has many `JSON.parse(...) as X` casts). Follow the rules in code you write. When you change a function that breaks one, fix it there if the fix stays small.

| Rule | Summary |
|------|---------|
| Discriminated unions | Model variants with a `kind` literal discriminant so impossible states can't be represented. No optional-field bags. |
| Branded types | Brand primitives with `& { readonly __brand: "X" }` so they can't be mixed up. Validate once at the boundary. A brand comes from a verifying type guard (`input is TaskId`), never from `as`. |
| Constructive modeling | Build the shape so the illegal value can't be constructed. `[T, ...T[]]` for non-empty, `[T, T][]` for even length, `start` plus `duration` for a range. Not a runtime guard, not a wish for refinement types. |
| Simplest total type | Keep `T[]` while every operation on it stays total. Strengthen to `NonEmpty<T>` only where the loose type forces `!`, a cast, or a "should never happen" throw. |
| `unknown` over `any` | Outside data is `unknown` until it is narrowed. |
| Wire types are generated | Every engine request, response and event type comes from `desktop/src/contract/generated.ts`, which `scripts/gen_contracts.py` writes from `atlas/api/contracts/`. Never hand-write a parallel type. A wire change starts in the Pydantic model (`atlas/api/AGENTS.md`). |
| No `as` casts | Every `as` is a runtime crash waiting. Cast only after validation. |
| Narrowing hierarchy | Discriminant switch > `in` operator > `typeof`/`instanceof` > user-defined type guard > `as`. |
| Type guards | Must verify the claim. A lying guard is worse than `as` because the bug hides behind a name that says it's safe. Name them `isX` or `hasX`. |
| Exhaustiveness | Inline `const _exhaustive: never = x;` in default arms so the compiler errors when a new variant is added. |
| `satisfies` over `as` | Validates the value without widening literal types. |
| Boundary validation | Parse where data crosses in, into a named type. Data the desktop kept itself (`localStorage`, the page copy in IndexedDB, files in `~/.atlas`) may come from an older version of the app, so narrow it from `unknown`. `Record<string, unknown>` (however spelled) stops at that parse. Trust types inside. |
| Derived types | Reach for `Pick`/`Omit`/`Parameters`/`ReturnType`/`Awaited`/`typeof` before declaring a new interface. |
| Object args | Pass objects, not positional, so argument order is self-documenting. Skip on hot paths (per-frame render, tokenizers, parsers). |
| Real tests | Don't mock what you can run. Prefer the framework's real test primitives (Vitest, Testing Library), and verify UI in a running build (read `.claude/skills/verify-atlas/SKILL.md` and follow it). Mock only what you can't run locally. |
| Logs | Warnings and errors reach the desktop's log (`main/log-file.ts`, scrubbed by `main/log-redaction.ts`). Log enough to debug from an id, never what the user said or typed, and no stray `console.log` in shipped code. |

Examples: `references/patterns.md`.
