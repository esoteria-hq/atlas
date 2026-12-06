// What main announces for a screen reader where the helper can't (Windows), for the alert region.
import { useStore } from "@nanostores/react";
import { atom } from "nanostores";
import { useEffect } from "react";
import { after } from "./timers";

/** How long an announcement stays in the region: long enough to be read once, then it goes, so
 * nothing stale is found there later. */
export const ANNOUNCED_MS = 10_000;

/** Main's last announcement, keyed by when it came so the same words said again are read again. */
export const $announced = atom<{ words: string; at: number } | null>(null);

/** Keeps `$announced` to main's announcements; returns the unsubscribe. */
export function followAnnouncements(
  mainWindow: Pick<Window["atlas"]["mainWindow"], "onAnnounce">,
): () => void {
  const off = mainWindow.onAnnounce?.((words) => {
    const said = { words, at: Date.now() };
    $announced.set(said);
    after(ANNOUNCED_MS, () => {
      if ($announced.get() === said) $announced.set(null);
    });
  });
  return () => off?.();
}

export function useMainAnnouncements(): { words: string; at: number } | null {
  useEffect(() => followAnnouncements(window.atlas.mainWindow), []);
  return useStore($announced);
}
