// Every word Group M puts on screen (FIX-SPEC-R6 S28 to S35), each once. A frame is a "view";
// the screen never says app for it, nor MCP, widget, embed, interactive or connector app, and a
// tool's own name is never printed.

/** The card's and the pane's label for assistive tech. */
export const viewLabel = (server: string) => `${server}'s view`;
/** Said to a screen reader while the view opens. */
export const openingView = (server: string) => `Opening ${server}'s view`;
/** The view did not start in time, or its page could not be served. */
export const couldNotOpen = (server: string) =>
  `Atlas couldn't open ${server}'s view. Nothing was changed.`;
export const TRY_AGAIN = "Try again";
/** The head's open key (S29). */
export const OPEN_BESIDE = "Open beside the chat";
/** A past view opened beside (S29). */
export const OUT_OF_DATE = "This view is out of date.";
export const SHOW_NEWEST = "Show the newest";
/** The box's placeholder while the pane shows a view or a Canvas (S31), and on Make's opened
 * piece (S13): one string, imported by both. */
export const SAY_WHAT_TO_CHANGE = "Say what to change";
/** The card's surface, for assistive tech only (S31); never printed. */
export const GO_IN = "Press Return to go in. Press Escape twice to come out.";
/** The refused line's key (S32). */
export const ASK_ATLAS = "Ask Atlas";
/** What `Ask Atlas` puts in an empty box (S32). */
export const askIn = (server: string) => `In ${server}: `;
/** Held on the user's yes (S32, views ask 31; needs Vivek: V43). */
export const WAITING_FOR_YES = "Waiting for your yes.";
/** A held request answered after ten minutes (S32). */
export const NOT_DECIDED = "Not decided yet.";
/** Over the box when a view put words in it (S33). */
export const fromView = (server: string) => `From ${server}'s view. Read it before you send.`;
/** The chip a view shared (S33, views ask 32, not yet on the list). */
export const fromViewChip = (server: string) => `From ${server}'s view`;
/** The Manage sheet's switch (S35). */
export const SHOW_VIEWS = "Show its views in Atlas";

/** The engine's refusal for a change asked from a view, its opening words as it says them
 * (`atlas/api/mcp_app_cards.py` ASK_IN_THE_CHAT; a unit test reads that file). Views ask 31
 * replaces matching the sentence with a typed reason. */
export const ASK_IN_THE_CHAT_OPENING = "This changes something in ";
/** The engine's word when a view's server did not answer (`mcp_app_cards.py`). */
export const DID_NOT_ANSWER_ENDING = " didn't answer the app.";
