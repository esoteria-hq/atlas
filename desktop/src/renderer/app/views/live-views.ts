// Which of a chat's views are live (FIX-SPEC-R6 S28): views of one kind share their server and
// tool. The newest of a kind is live and the older ones are past: shown as rows, out of date.
// Of the live ones only the three newest in the chat mount a frame; the rest are rows that mount
// when opened. A chat full of one app's views keeps one frame, not a wall of them.
import type { McpAppCard } from "../../../contract/generated";

/** The most frames one chat mounts at once. */
export const MOST_FRAMES = 3;

export type Liveness = "frame" | "row" | "past";

const kindOf = (card: Pick<McpAppCard, "server" | "tool">) =>
  JSON.stringify([card.server, card.tool]);

/** Each card's place by its id, from the chat's cards oldest first. */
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

/** The newest card of the same kind as `card`, for a past view's `Show the newest`. */
export function newestOfKind<Card extends Pick<McpAppCard, "id" | "server" | "tool">>(
  cards: readonly Card[],
  card: Pick<McpAppCard, "server" | "tool">,
): Card | null {
  const kind = kindOf(card);
  return [...cards].reverse().find((each) => kindOf(each) === kind) ?? null;
}
