// The rep's words as Files searches by them: split on anything but letters and digits, with case
// and accents folded, so "Résumé," finds resume.pdf in Spotlight's query, the walk and the name check.

/** `text` in lower case without its accents. */
export function folded(text: string): string {
  return text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
}

/** The words in `said`, folded, punctuation dropped: only letters and digits, so a word never
 * carries a mark that could end a quoted query. */
export function wordsOf(said: string | null): string[] {
  return folded(said ?? "")
    .split(/[^\p{L}\p{N}]+/u)
    .filter(Boolean);
}
