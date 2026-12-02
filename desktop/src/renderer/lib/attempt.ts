// A promise's result as a value, so a handler acts on it after the await instead of in
// try/catch/finally, which React's compiler can't compile (tests/react-compiler.ts).

export type Attempt<T> = { ok: true; value: T } | { ok: false; error: unknown };

/** Waits for `promise` and says how it went; never rejects. */
export async function attempt<T>(promise: Promise<T>): Promise<Attempt<T>> {
  try {
    return { ok: true, value: await promise };
  } catch (error) {
    return { ok: false, error };
  }
}
