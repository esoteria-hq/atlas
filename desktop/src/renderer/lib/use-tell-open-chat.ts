// Main hears which chat the main window has open (`mainWindow.openChat`), so an error the desktop
// logs joins that chat's Trace (main/beats.ts `beatErrors`); off a chat, none is.
import type { ReadableAtom } from "nanostores";
import { useEffect } from "react";

/** Where the window is, as far as this needs: the screen and the record it is on. */
interface Place {
  section: string;
  id: string | null;
}

/** Tells main the chat open now and each change of it; none on any other screen. */
export function useTellOpenChat($nav: ReadableAtom<Place>): void {
  useEffect(() => {
    const tell = window.atlas.mainWindow.openChat;
    if (!tell) return undefined;
    let told: string | null | undefined;
    const follow = ({ section, id }: Place) => {
      const open = section === "session" ? id : null;
      if (open === told) return;
      told = open;
      tell(open);
    };
    follow($nav.get());
    return $nav.listen(follow);
  }, [$nav]);
}
