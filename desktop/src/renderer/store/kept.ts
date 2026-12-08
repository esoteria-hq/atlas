// A string kept in localStorage, read and written for the owners of stored values only.

/** What is kept under `key`, null when nothing is; `refused` when storage is blocked. */
export function readKept(key: string, refused: string | null = null): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return refused;
  }
}

/** Let go of every key of the family `prefix` names (a key ending in '.' or ':'). */
export function forgetFamily(prefix: string): void {
  try {
    const keys = Array.from({ length: localStorage.length }, (_, at) => localStorage.key(at));
    for (const key of keys) if (key?.startsWith(prefix)) localStorage.removeItem(key);
  } catch {
    // Blocked storage kept nothing to forget.
  }
}

/** What `keys` keep now, and the way to put it back: for an owner whose values outlast Sign out's
 * emptying of the browser's storage (store/sign-out.ts). */
export function holdKept(keys: readonly string[]): () => void {
  const held = keys.map((key) => [key, readKept(key)] as const);
  return () => {
    for (const [key, value] of held) if (value !== null) keep(key, value);
  };
}

/** Keep `value` under `key`, or let it go when null. */
export function keep(key: string, value: string | null): void {
  try {
    if (value === null) localStorage.removeItem(key);
    else localStorage.setItem(key, value);
  } catch {
    // Blocked storage: shown again, or asked again, next time.
  }
}
