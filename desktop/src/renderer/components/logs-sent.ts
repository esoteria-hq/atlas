// Help, Send logs to Esoteria (main/desktop-logs.ts): the window says how the send went in a toast,
// in main's words.
import { useEffect } from "react";
import { toast } from "./toast";

/** A toast for each send of the desktop's logs main tells of. */
export function useSayLogsSent(): void {
  useEffect(() => window.atlas.logs?.onSent((said) => void toast(said)), []);
}
