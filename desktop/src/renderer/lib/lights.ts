// The six inks a thing is marked in, named for the light of one day.
// Each says what kind of thing it is, only in a corner of its card, its icon and a person's face;
// amber is also the user's move. Grow's ice and Save's ember are money's, and none of these.
// Their values are in app/main-window.css, under [data-light].
export type Light = "dawn" | "amber" | "pine" | "lake" | "dusk" | "night";

/** A steady number for some words, the same on every computer (FNV-1a). */
export function markOf(words: string): number {
  let hash = 0x811c9dc5;
  for (const letter of words.trim().toLowerCase()) {
    hash ^= letter.codePointAt(0) ?? 0;
    hash = Math.imul(hash, 0x01000193);
  }
  return hash >>> 0;
}

/** A person's own light: never amber, which would say something waits on the user. */
const FACES: readonly Light[] = ["night", "dawn", "lake", "dusk", "pine"];
export const faceLight = (name: string): Light =>
  FACES[(markOf(name) >>> 9) % FACES.length] ?? "night";
