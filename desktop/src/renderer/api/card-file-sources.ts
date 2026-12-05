// A card file (an attachment), shown beside the chat as it would be sent; its id carries card and
// file.
import type { EngineClient } from "../../shared/engine-client";
import { type EngineRoutes, withEngineFiles } from "./engine-reads";
import type { AtlasSources } from "./sources";

const PREFIX = "card-file:";

/** Where a card file is: its card, its place on the card (from 0) and the name the card showed. */
interface CardFilePlace {
  cardId: string;
  index: number;
  name: string;
}

export const cardFileId = ({ cardId, index, name }: CardFilePlace): string =>
  `${PREFIX}${cardId}:${index}:${encodeURIComponent(name)}`;

export function cardFileOf(id: string): CardFilePlace | null {
  if (!id.startsWith(PREFIX)) return null;
  const [cardId, index, name] = id.slice(PREFIX.length).split(":");
  return cardId && index && name !== undefined
    ? { cardId, index: Number(index), name: decodeURIComponent(name) }
    : null;
}

const which = (place: CardFilePlace) => ({
  approval_id: place.cardId,
  index: place.index,
  name: place.name,
});

async function cardFileBytes(engine: EngineClient, place: CardFilePlace): Promise<Uint8Array> {
  const chunks: Uint8Array[] = [];
  let offset = 0;
  for (;;) {
    const chunk = await engine.request("approval.card_file", { ...which(place), offset });
    const data = Uint8Array.from(atob(chunk.data), (c) => c.charCodeAt(0));
    chunks.push(data);
    offset = chunk.next_offset;
    if (chunk.eof || data.length === 0) break;
  }
  const whole = new Uint8Array(offset);
  let at = 0;
  for (const piece of chunks) {
    whole.set(piece, at);
    at += piece.length;
  }
  return whole;
}

/** `sources` with every `card-file:` id read from the engine. */
export function withCardFiles<S extends EngineRoutes>(
  engine: EngineClient,
  sources: S,
): S & Pick<AtlasSources, "filePicture"> {
  return withEngineFiles(
    {
      of: cardFileOf,
      bytes: (place) => cardFileBytes(engine, place),
      text: (place) => engine.request("approval.card_file_text", which(place)),
      sheets: (place) => engine.request("approval.card_file_sheets", which(place)),
      picture: (place) => engine.request("approval.card_file_picture", which(place)),
    },
    sources,
  );
}
