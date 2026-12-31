// How a card sends the user's decision; provided by the view showing the transcript.
import { createContext } from "react";
import type { Decide } from "../../store/chat-cards";

export type { Decide } from "../../store/chat-cards";

/** How a card sends the user's decision; the view showing the transcript provides it. */
export const DecideContext = createContext<Decide>(() => undefined);

/** A group's Send all, held for its Undo (store/group-press.ts): how many it sends, for how long,
 * and what takes it back. */
export interface GroupSend {
  readonly count: number;
  readonly waitMs: number;
  readonly undo: () => void;
}

/** Where the open group goes at once and its Undo stands in a note (Needs you); null where the
 * group's own card counts it down. */
export const GroupGoesContext = createContext<((send: GroupSend) => void) | null>(null);
