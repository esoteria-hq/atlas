/** `words` without the dots and room left after the last of them, as a row's empty cells leave. */
export function withoutEndDots(words: string): string {
  let end = words.length;
  while (end > 0 && " \u00b7".includes(words.charAt(end - 1))) end--;
  return words.slice(0, end);
}
