// What the side pane holds beside a chat, as the box and the pane's light read it.
import { useStore } from "@nanostores/react";
import { useFile } from "../../api/files";
import { useSidePane } from "../../store/side-pane";
import { isCanvas } from "../files/download";

export function usePaneHoldsWork(sessionId: string | null): boolean {
  const pane = useSidePane();
  const showing = pane.of(useStore(pane.$pane), sessionId).showing;
  const file = useFile(showing?.kind === "file" ? showing.id : null).data;
  return showing?.kind === "view" || (showing?.kind === "file" && isCanvas(file));
}
