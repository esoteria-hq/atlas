// Whether a file (or a coding job's work) is open in the session's side pane, and the press that
// shows or hides it there: a file Atlas made and a file on the user's Mac open the same way. It
// lives beside the pane, not in the Session page's folder, so a card's files reach it without
// importing the Session page.
import { useStore } from "@nanostores/react";
import { type PaneItem, sameItem, useSidePane } from "../../store/side-pane";
import { useChatStores } from "../session/chat-context";

export const useSessionId = () => useStore(useChatStores().chat.$chat).sessionId;

/** Whether `item` is in the side pane, and the press that shows or hides it there. */
export function usePaneToggle(item: PaneItem) {
  const sessionId = useSessionId();
  const pane = useSidePane();
  const open = sameItem(pane.of(useStore(pane.$pane), sessionId).showing, item);
  return { open, toggle: () => (open ? pane.close(sessionId) : pane.open(sessionId, item)) };
}
