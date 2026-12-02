// A string kept in localStorage, read and written for the owners of stored values only
// (stored-values.json; the lint refuses this module anywhere else). A window whose storage is
// blocked keeps nothing, which a per-viewer convenience can live with.

/** What is kept under `key`, null when nothing is; `refused` when storage is blocked. */
export function readKept(key: string, refused: string | null = null): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return refused;
  }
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
