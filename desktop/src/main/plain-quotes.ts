// Apostrophes and quotes as the user types them: Messages, Notes and most editors write curly ones
// where the user types straight ones, so words are matched with either alike.

const SINGLE = /[‘’‚‛ʼ]/g;
const DOUBLE = /[“”„‟]/g;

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
