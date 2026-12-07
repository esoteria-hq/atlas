// The lit card, found by focus and scroll code wherever it is: elsewhere it wears the dot light
// (`.dotlight`, paper.css); on Work's pages, which draw no light, it carries Work's own marker.
import { createContext } from "react";

/** Work's mark on its lit card, in place of the dot light. */
export const WORK_LIT = { "data-work-lit": "" } as const;

/** Every lit card, with or without its light. */
export const LIT_CARD = ".dotlight, [data-work-lit]";

/** True inside a Work page: a lit card there is marked, not lit, and the Atlas line has no orb. */
export const WithoutLight = createContext(false);
