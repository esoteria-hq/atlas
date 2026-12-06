// Which of a chat's views are live: the newest of a kind is live, the older ones past.
import type { McpAppCard } from "../../../contract/generated";

export const MOST_FRAMES = 3;

export type Liveness = "frame" | "row" | "past";

const kindOf = (card: Pick<McpAppCard, "server" | "tool">) =>
  JSON.stringify([card.server, card.tool]);

export function liveViews(
  cards: readonly Pick<McpAppCard, "id" | "server" | "tool">[],
): Map<string, Liveness> {
  const out = new Map<string, Liveness>();
  const seenKinds = new Set<string>();
  let frames = 0;
  for (const card of [...cards].reverse()) {
    const kind = kindOf(card);
    if (seenKinds.has(kind)) {
      out.set(card.id, "past");
      continue;
    }
    seenKinds.add(kind);
    out.set(card.id, frames < MOST_FRAMES ? "frame" : "row");
    if (frames < MOST_FRAMES) frames += 1;
  }
  return out;
}

export function newestOfKind<Card extends Pick<McpAppCard, "id" | "server" | "tool">>(
  cards: readonly Card[],
  card: Pick<McpAppCard, "server" | "tool">,
): Card | null {
  const kind = kindOf(card);
  return [...cards].reverse().find((each) => kindOf(each) === kind) ?? null;
}
