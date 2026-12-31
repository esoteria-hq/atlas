// Words as Atlas says them, whatever page they are on.

export const cap = (word: string) => word.charAt(0).toUpperCase() + word.slice(1);

/** A name's possessive: "Dana's", "Sales Tools'" for a name ending in s, and a name already
 * possessive ("Partners'", "McDonald's") as it is. */
export function possessive(name: string): string {
  if (/['’]s?$/i.test(name)) return name;
  return /s$/i.test(name) ? `${name}'` : `${name}'s`;
}

/** What a book's money is, after its figure: "$5,000 earned" once it has happened, "$5,000 to earn"
 * while it may. */
export const bookWord = (book: "grow" | "save", done = false): string =>
  book === "grow" ? (done ? "earned" : "to earn") : done ? "saved" : "to save";

/** A saving's figure alone, where the engine sends it with its word: "$25" of "Save $25". */
export const bareSaving = (display: string): string => display.trim().replace(/^saved?\s+/i, "");

export const lower = (text: string) => text.charAt(0).toLowerCase() + text.slice(1);
