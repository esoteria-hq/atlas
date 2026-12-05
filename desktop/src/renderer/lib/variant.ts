// Taste sets for a design review: a few variants of one screen, picked by a kept `atlas-variant-`
// value.

export type Variant = "a" | "b" | "c" | "d";

const PREFIX = "atlas-variant-";

function rated(): boolean {
  return import.meta.env.DEV || !!window.atlas?.verify;
}

function keyOf(name: string): string {
  return `${PREFIX}${name}`;
}

/** The variant of taste set `name` this window shows; always "a" in a packaged build. */
export function variant(name: string): Variant {
  if (!rated()) return "a";
  try {
    const kept = localStorage.getItem(keyOf(name));
    return kept === "b" || kept === "c" || kept === "d" ? kept : "a";
  } catch {
    return "a";
  }
}

/** Keeps the variant a review capture shows ("a" lets it go); nothing in a packaged build. */
export function setVariant(name: string, shown: Variant): void {
  if (!rated()) return;
  try {
    if (shown === "a") localStorage.removeItem(keyOf(name));
    else localStorage.setItem(keyOf(name), shown);
  } catch {
    // Blocked storage: the default shows.
  }
}
