// Whether a file is open in the session's side pane, and the press that shows or hides it there.
import { useStore } from "@nanostores/react";
import { type PaneItem, sameItem, useSidePane } from "../../store/side-pane";
import { useChatStores } from "../session/chat-context";

export const useSessionId = () => useStore(useChatStores().chat.$chat).sessionId;

export function usePaneToggle(item: PaneItem) {
  const sessionId = useSessionId();
  const pane = useSidePane();
  const open = sameItem(pane.of(useStore(pane.$pane), sessionId).showing, item);
  return { open, toggle: () => (open ? pane.close(sessionId) : pane.open(sessionId, item)) };
}
