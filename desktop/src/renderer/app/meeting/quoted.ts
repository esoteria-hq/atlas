// The transcript line some words of the write-up were said on.
import type { MeetingTranscriptTurn } from "../../api/meeting";

const plain = (words: string) =>
  words
    .toLowerCase()
    .replace(/[’‘]/g, "'")
    .replace(/[^\p{L}\p{N}' ]+/gu, " ")
    .replace(/\s+/g, " ")
    .trim();

/** Its place in the transcript, or null where the words aren't in it as they were quoted. */
export function turnOf(
  turns: readonly MeetingTranscriptTurn[],
  quote: string | null | undefined,
): number | null {
  const said = plain(quote ?? "");
  if (said.length < 4) return null;
  const at = turns.findIndex((turn) => {
    const line = plain(turn.text);
    // A quote may run over the line it starts on.
    return line.includes(said) || (line.length > 12 && said.startsWith(line));
  });
  return at === -1 ? null : at;
}
