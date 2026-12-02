// Apostrophes and quotes as the rep types them: Messages, Notes and most editors write curly ones
// (’ “ ”) where the rep types straight ones (' "), so the rep's words are matched with either alike.

const SINGLE = /[‘’‚‛ʼ]/g;
const DOUBLE = /[“”„‟]/g;

/** `text` with every curly apostrophe and quote straight. */
export function plainQuotes(text: string): string {
  return text.replace(SINGLE, "'").replace(DOUBLE, '"');
}

/** The ways `word` is written, straight and curly (an apostrophe as ’, quotes as “ then ”), for a
 * search that can only match text as written. */
export function quoteSpellings(word: string): string[] {
  const straight = plainQuotes(word);
  let opened = false;
  const curly = straight.replace(/['"]/g, (mark) => {
    if (mark === "'") return "’";
    opened = !opened;
    return opened ? "“" : "”";
  });
  return curly === straight ? [straight] : [straight, curly];
}
