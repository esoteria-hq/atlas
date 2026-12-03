// Taste sets for a design review (REDESIGN-R5 16, FIX-SPEC-R5 R30): a few resolved variants of one
// screen, picked by a value in this computer's storage, so each can be captured and rated. Only a
// build that is not packaged reads it (a development build, or a verify-atlas run, which alone has
// `window.atlas.verify`); every packaged build is "a", and no variant code path runs there. The one
// owner of the `atlas-variant-` keys (stored-values.json).

export type Variant = "a" | "b" | "c" | "d";

const PREFIX = "atlas-variant-";

/** Whether this build may show a taste set's other variants. */
function rated(): boolean {
  return import.meta.env.DEV || !!window.atlas?.verify;
}

function keyOf(name: string): string {
  return `${PREFIX}${name}`;
}

/** The variant of taste set `name` this window shows: "a" unless a build that is not packaged has
 * "b", "c" or "d" kept for it. */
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
