// Narrowing outside data from unknown: what the desktop kept (localStorage, the page copy, files
// in ~/.atlas, possibly written by an older app) or read from a process, checked before trusted.

/** A plain object whose fields are still unknown; arrays and functions are not records. */
export function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** The parsed value, or undefined when the text is not JSON; never throws. */
export function readJson(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return undefined;
  }
}

/** The `code` an error carries (a Node `ENOENT`, an engine error code), else undefined. */
export function errorCode(error: unknown): unknown {
  return isRecord(error) ? error.code : undefined;
}

export function isString(value: unknown): value is string {
  return typeof value === "string";
}

export function isStringOrNull(value: unknown): value is string | null {
  return value === null || typeof value === "string";
}

/** A number that is neither NaN nor infinite. */
export function isFiniteNumber(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

export function isStringList(value: unknown): value is string[] {
  return Array.isArray(value) && value.every((item) => typeof item === "string");
}

/** An optional field: absent, or present and passing its check. */
export function isOptional(value: unknown, check: (present: unknown) => boolean): boolean {
  return value === undefined || check(value);
}
