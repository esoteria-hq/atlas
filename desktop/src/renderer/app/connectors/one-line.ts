// What a tile says under a name: a description's first thought, without the rest or its full stop.

/** The end of a sentence or a colon, never the dot inside a name ("n8n.io") or a number. */
const FIRST_THOUGHT = /^(.{12,}?)[.:;!?](?=\s|$)/s;

export function oneLine(words: string): string {
  const said = words.trim();
  return (FIRST_THOUGHT.exec(said)?.[1] ?? said).replace(/[.\s]+$/, "");
}
