// The checks generated.ts builds its contract guards from (scripts/gen_contracts.py).
import { isRecord } from "../shared/narrow";

export type Guard<T> = (value: unknown) => value is T;

export const isText: Guard<string> = (value): value is string => typeof value === "string";
export const isNumber: Guard<number> = (value): value is number => typeof value === "number";
export const isFlag: Guard<boolean> = (value): value is boolean => typeof value === "boolean";

export function oneOf<const T extends readonly string[]>(...members: T): Guard<T[number]> {
  return (value): value is T[number] => members.some((member) => member === value);
}

export function orNull<T>(guard: Guard<T>): Guard<T | null> {
  return (value): value is T | null => value === null || guard(value);
}

export function listOf<T>(guard: Guard<T>): Guard<T[]> {
  return (value): value is T[] => Array.isArray(value) && value.every((item) => guard(item));
}

/** An object whose every field of T passes its check; fields beyond T's pass, as a newer server
 * may send more. */
export function shaped<T extends object>(fields: { [K in keyof T]-?: Guard<T[K]> }): Guard<T> {
  const checks: [string, Guard<unknown>][] = Object.entries(fields);
  return (value): value is T =>
    isRecord(value) && checks.every(([key, check]) => check(value[key]));
}
