# TypeScript patterns

Code examples for each rule in `SKILL.md`.

## Branded types

Brand primitives so they can't be mixed up. Validate once at the boundary. Downstream code trusts the type.

```ts
type TaskId = string & { readonly __brand: "TaskId" };

function isTaskId(input: string): input is TaskId {
  return isUUID(input);
}

function parseTaskId(input: string): TaskId {
  if (!isTaskId(input)) throw new Error(`Invalid task id: ${input}`);
  return input;
}

function openTask(id: TaskId): void {
  /* input is trusted */
}
```

Match the `readonly __brand: 'X'` shape. Don't invent a new convention.

## Discriminated unions

Model variants with a literal discriminant. Every variant shares the field name and each variant's value is unique, so impossible combos can't be represented.

```ts
// Don't. Boolean + optionals lets contradictory states exist.
type DiffState = { loading: boolean; diff?: GitDiff; error?: string };

// Do. Only valid states exist.
type DiffState =
  | { kind: "loading" }
  | { kind: "ready"; diff: GitDiff }
  | { kind: "error"; error: string };
```

Pick one discriminant name (`kind`, `type`, `tag`) and stick to it.

## Constructive modeling

Build the type from parts that are all legal instead of restricting a loose type with runtime checks.

Non-empty, via a variadic tuple:

```ts
type NonEmpty<T> = [T, ...T[]];

// Don't: T[] plus a length check every caller must repeat
function pickWinner(entries: string[]): string {
  if (entries.length === 0) throw new Error("no entries");
  return entries[Math.floor(Math.random() * entries.length)];
}

// Do: an empty value of the type can't exist
function pickWinner(entries: NonEmpty<string>): string {
  return entries[Math.floor(Math.random() * entries.length)];
}
```

Where a plain `T[]` arrives, narrow once with a guard. The fact then travels in the type:

```ts
const isNonEmpty = <T>(arr: T[]): arr is NonEmpty<T> => arr.length > 0;
```

Even length, as pairs:

```ts
type Pairs<T> = [T, T][];
```

A time range, as start plus duration:

```ts
// Don't: a comment holds the invariant
type TimeRange = { start: Date; end: Date }; // start <= end

// Do: a negative range can't be written; derive end when needed
type TimeRange = { start: Date; durationMs: number };
```

Keep `durationMs` a plain number. Brand it (per Branded types) only if a raw number could be passed where a duration is expected, not by reflex. Pick the representation that makes the bad state unconstructable, then expose the reading you need on top (`pairs.flat()`, a `rangeEnd()` helper).

## Simplest total type

Don't strengthen everything. Keep `T[]` when every operation on it is total:

```ts
const sum = (xs: number[]) => xs.reduce((a, b) => a + b, 0); // [] is 0, fine
```

Strengthen when the loose type forces a lie at a use site. The tells are `!`, `arr[0] as T`, and a "should never happen" throw:

```ts
// Don't: partiality smuggled past the compiler
function newestSession(sessions: Session[]): Session {
  return sessions.at(0)!;
}

// Do: strengthen the input; the assertion disappears
function newestSession(sessions: NonEmpty<Session>): Session {
  return sessions[0];
}
```

Weakening the result to `Session | undefined` is the other total signature.

## `unknown` over `any`

External data is always `unknown`. Narrow before use.

```ts
// Don't
function handle(input: any) {
  return input.foo.bar;
}

// Do
function handle(input: unknown) {
  if (typeof input === "object" && input !== null && "foo" in input) {
    // narrowed; compiler verifies access
  }
}
```

External sources include RPC payloads, `JSON.parse`, `postMessage`, IPC, file contents, environment variables, database results.

## Wire types are generated

Every request, response and event the engine sends has one type, generated from its Pydantic model in `atlas/api/contracts/` into `desktop/src/contract/generated.ts` by `uv run python scripts/gen_contracts.py`. Import it. Don't write a second interface that can drift from it.

```ts
// Don't. A hand-written copy of a contract shape.
type CardRow = { id: string; kind: string; summary?: string };

// Do. Import the generated type, and narrow it with Pick when only part is needed.
import type { ApprovalCard } from "../../contract/generated";
function renderCardRow(card: Pick<ApprovalCard, "id" | "kind" | "summary">) {
  /* ... */
}
```

A wire change starts in the Pydantic model, then the generator runs. `tests/scripts/test_gen_contracts.py` fails while `generated.ts` is out of date.

The gateway's account answers, which a desktop or website of another version reads, also get a generated guard (`isAccountView`…, built from `contract/guards.ts`'s checks), and `shared/gateway-answer.ts`'s `contractAnswer` takes one. The engine's frames get none and are trusted as sent: a guard that wrongly refused a frame would stop the app.

## No `as` casts

Every `as` is a potential runtime crash. Cast only after the type system has verified the claim.

Data the desktop kept itself (`localStorage`, the page copy in IndexedDB, a JSON file in `~/.atlas`) may have been written by an older version of the app. Narrow it from `unknown` with a guard that checks every field it claims.

```ts
type SetupDraft = { name: string; prompt: string };

// Don't. Trusts whatever an older app version wrote.
const draft = JSON.parse(raw) as SetupDraft;

// Don't. The guard claims SetupDraft but checks only one field.
function isSetupDraft(data: unknown): data is SetupDraft {
  return typeof data === "object" && data !== null && "name" in data;
}

// Do. The guard checks every field it claims.
function isSetupDraft(data: unknown): data is SetupDraft {
  return (
    typeof data === "object" &&
    data !== null &&
    "name" in data &&
    typeof data.name === "string" &&
    "prompt" in data &&
    typeof data.prompt === "string"
  );
}

function readSetupDraft(raw: string): SetupDraft | null {
  const data: unknown = JSON.parse(raw);
  return isSetupDraft(data) ? data : null;
}
```

When refactoring an `as` out of existing code, identify why TypeScript can't infer:

- Missing discriminant: add one, switch to a discriminated union.
- Overly wide source type (e.g. `Record<string, unknown>`): narrow it.
- Untyped boundary: import the generated contract type, or narrow stored data with a guard. Don't add a schema library for one guard.
- Genuinely inexpressible: use a branded type or `satisfies`.

## Narrowing hierarchy

From best to last-resort:

1. **Discriminated union switch / if.** Compiler narrows automatically.
2. **`in` operator.** `"key" in obj` narrows to variants containing that key.
3. **`typeof` / `instanceof`.** For primitives and class instances.
4. **User-defined type guard.** When the above aren't enough.
5. **`as` cast.** Only after validation.

```ts
function area(s: Shape): number {
  if ("radius" in s) return Math.PI * s.radius ** 2; // narrowed to circle
  return s.width * s.height; // narrowed to rect
}
```

## Type guards

A guard must actually verify the claim. A lying guard is worse than `as`.

```ts
function isCircle(s: Shape): s is Shape & { kind: "circle" } {
  return s.kind === "circle";
}
```

Prefer discriminant narrowing when possible.

## Exhaustiveness

In default arms, assign the discriminant to a `never`-typed local.

```ts
// Value-returning switch
function area(s: Shape): number {
  switch (s.kind) {
    case "circle":
      return Math.PI * s.radius ** 2;
    case "rect":
      return s.width * s.height;
    default: {
      const _exhaustive: never = s;
      return _exhaustive;
    }
  }
}

// Void switch
function handle(s: Shape): void {
  switch (s.kind) {
    case "circle":
      drawCircle(s);
      break;
    case "rect":
      drawRect(s);
      break;
    default: {
      const _exhaustive: never = s;
      void _exhaustive;
    }
  }
}
```

Return-style in value-returning switches, void-style in statement switches.

## `satisfies` over `as`

`satisfies` validates without widening literal types.

```ts
// Don't. Widens, loses literal types.
const config = { theme: "dark", cols: 3 } as Config;

// Do. Validates AND preserves literal types.
const config = { theme: "dark", cols: 3 } satisfies Config;
// config.theme is "dark" (literal), not string
```

## Boundary validation

Validate once where data crosses in. Trust types inside.

- **Engine frames:** typed by the generated contract. The engine validated them with Pydantic before sending.
- **Data the desktop kept:** a versioned shape, narrowed from `unknown`, with the parse in a try/catch so a bad copy is dropped instead of crashing the window.
- **Don't re-validate** deep in call chains.

## Derived types

When a type already exists, derive from it instead of duplicating it.

```ts
// Don't. Duplicate shape, drifts when the contract changes.
type CardSummary = { id: string; summary: string };

// Do. Derive from the generated contract type.
import type { ApprovalCard } from "../../contract/generated";
type CardSummary = Pick<ApprovalCard, "id" | "summary">;
```

Reach for `Pick`, `Omit`, `Parameters`, `ReturnType`, `Awaited`, `typeof` before writing a new interface.

## Object args

```ts
// Don't. Swap two args, still compiles.
openFile(uri, {
  startLineNumber: 10,
  startColumn: 1,
  endLineNumber: 10,
  endColumn: 1,
});

// Do. Order-independent, self-documenting.
openFile({
  uri,
  selection: {
    startLineNumber: 10,
    startColumn: 1,
    endLineNumber: 10,
    endColumn: 1,
  },
});
```

Skip on hot paths: per-frame render, tokenizers, parsers, anything in a tight loop where the allocation cost matters.
