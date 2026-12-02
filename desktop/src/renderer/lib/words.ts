// Words as Atlas says them, whatever page they are on.

/** A word from Atlas's vocabulary, capitalised: "client" is "Client". */
export const cap = (word: string) => word.charAt(0).toUpperCase() + word.slice(1);

/** A name's possessive: "Dana's", "Sales Tools'" for a name ending in s, and a name already
 * possessive ("Partners'", "McDonald's") as it is. */
export function possessive(name: string): string {
  if (/['’]s?$/i.test(name)) return name;
  return /s$/i.test(name) ? `${name}'` : `${name}'s`;
}

/** A sentence's first word, lower case, to sit inside another sentence. */
export const lower = (text: string) => text.charAt(0).toLowerCase() + text.slice(1);
