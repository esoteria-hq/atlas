// Every word the views put on screen, each once: a frame is a "view", never an app or widget.

export const viewLabel = (server: string) => `${server}'s view`;
export const openingView = (server: string) => `Opening ${server}'s view`;
export const couldNotOpen = (server: string) =>
  `Atlas couldn't open ${server}'s view. Nothing was changed.`;
export const TRY_AGAIN = "Try again";
export const OPEN_BESIDE = "Open beside the chat";
export const OUT_OF_DATE = "This view is out of date.";
export const SHOW_NEWEST = "Show the newest";
export const SAY_WHAT_TO_CHANGE = "Say what to change";
export const GO_IN = "Press Return to go in. Press Escape twice to come out.";
export const ASK_ATLAS = "Ask Atlas";
export const askIn = (server: string) => `In ${server}: `;
export const WAITING_FOR_YES = "Waiting for your yes.";
export const NOT_DECIDED = "Not decided yet.";
export const fromView = (server: string) => `From ${server}'s view. Read it before you send.`;
export const fromViewChip = (server: string) => `From ${server}'s view`;
export const SHOW_VIEWS = "Show its views in Atlas";

/** The opening of the engine's `ASK_IN_THE_CHAT` (atlas/api/mcp_app_cards.py), word for word. */
export const ASK_IN_THE_CHAT_OPENING = "This changes something in ";
/** The engine's word when a view's server did not answer (atlas/api/mcp_app_cards.py). */
export const DID_NOT_ANSWER_ENDING = " didn't answer the app.";
