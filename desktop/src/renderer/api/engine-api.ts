// Domain-scoped APIs wired directly to EngineClient, cached per engine instance, with
// per-engine overrides used by preview and tests.
import type { EngineClient } from "../../shared/engine-client";
import { useEngine } from "./engine-context";

type ApiPatch<T extends object> = { [K in keyof T]?: T[K] | undefined };

export interface EngineApi<T extends object> {
  of(engine: EngineClient): T;
  override(engine: EngineClient, patch: ApiPatch<T>): void;
  replace(engine: EngineClient, value: T): void;
}

type StoredOverride<T extends object> =
  { mode: "patch"; value: ApiPatch<T> } | { mode: "replace"; value: T };

function applyPatch<T extends object>(base: T, patch: ApiPatch<T>): T {
  const out: T = { ...base };
  for (const [key, value] of Object.entries(patch)) {
    if (value === undefined) Reflect.deleteProperty(out, key);
    else Reflect.set(out, key, value);
  }
  return out;
}

export function defineEngineApi<T extends object>(
  _name: string,
  build: (engine: EngineClient) => T,
): EngineApi<T> {
  const cache = new WeakMap<EngineClient, T>();
  const overrides = new WeakMap<EngineClient, StoredOverride<T>>();
  const of = (engine: EngineClient): T => {
    const existing = cache.get(engine);
    if (existing) return existing;
    const stored = overrides.get(engine);
    const resolved =
      stored?.mode === "replace"
        ? stored.value
        : stored?.mode === "patch"
          ? applyPatch(build(engine), stored.value)
          : build(engine);
    cache.set(engine, resolved);
    return resolved;
  };
  return {
    of,
    override(engine, patch) {
      const prev = overrides.get(engine);
      if (prev?.mode === "replace") {
        overrides.set(engine, { mode: "replace", value: applyPatch(prev.value, patch) });
      } else {
        overrides.set(engine, { mode: "patch", value: { ...prev?.value, ...patch } });
      }
      cache.delete(engine);
    },
    replace(engine, value) {
      overrides.set(engine, { mode: "replace", value });
      cache.delete(engine);
    },
  };
}

export function useEngineApi<T extends object>(api: EngineApi<T>): T {
  return api.of(useEngine());
}
