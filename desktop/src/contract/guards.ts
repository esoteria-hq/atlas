// The checks generated.ts builds its guards from (`isAccountView`…, scripts/gen_contracts.py):
// each passes a value of exactly its type, so a guard built from them for a contract model claims
// no more than it checks. Fields beside the model's pass: a newer server may send more.
import { isRecord } from "../shared/narrow";

/** A check that a value is a T. */
export type Guard<T> = (value: unknown) => value is T;

export const isText: Guard<string> = (value): value is string => typeof value === "string";
export const isNumber: Guard<number> = (value): value is number => typeof value === "number";
export const isFlag: Guard<boolean> = (value): value is boolean => typeof value === "boolean";

/** One of `members`. */
export function oneOf<const T extends readonly string[]>(...members: T): Guard<T[number]> {
  return (value): value is T[number] => members.some((member) => member === value);
}

/** A T, or null. */
export function orNull<T>(guard: Guard<T>): Guard<T | null> {
  return (value): value is T | null => value === null || guard(value);
}

/** A list of T. */
export function listOf<T>(guard: Guard<T>): Guard<T[]> {
  return (value): value is T[] => Array.isArray(value) && value.every((item) => guard(item));
}

/** An object whose every field of T passes that field's check; the compiler holds `fields` to
 * one check per field of T, each for that field's type. */
export function shaped<T extends object>(fields: { [K in keyof T]-?: Guard<T[K]> }): Guard<T> {
  const checks: [string, Guard<unknown>][] = Object.entries(fields);
  return (value): value is T =>
    isRecord(value) && checks.every(([key, check]) => check(value[key]));
}
