// How a card sends the user's decision; provided by the view showing the transcript.
import { createContext } from "react";
import type { Decide } from "../../store/chat-cards";

export type { Decide } from "../../store/chat-cards";

/** How a card sends the user's decision; the view showing the transcript provides it. */
export const DecideContext = createContext<Decide>(() => undefined);
