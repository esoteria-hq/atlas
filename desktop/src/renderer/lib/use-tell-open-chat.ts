// Main hears which chat the main window has open, so an error the desktop logs joins that chat's
// Trace.
import type { ReadableAtom } from "nanostores";
import { useEffect } from "react";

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
