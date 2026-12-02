// The page copy's files (renderer/api/page-copy-shelf.ts). IndexedDB keeps a cleared or
// overwritten record's words in its files until it next compacts, which may be never for a copy
// this small, and deleting the database leaves them too (seen 2026-11-13). Chromium's own clear
// deletes the files: what emptying the copy does at sign-out and after a Forget.
import type { Session } from "electron";
import { pageCopyEdge } from "../preload/edges/page-copy";
import { answer } from "./answer";

/** A window's page as erasing needs it: where it is, and its session. */
interface PageWindow {
  getURL(): string;
  session: Pick<Session, "clearStorageData">;
}

/** Deletes the IndexedDB files of `window`'s page, which hold only the page copy. */
export async function erasePageCopy(window: PageWindow): Promise<void> {
  const page = new URL(window.getURL());
  // A file page's origin is "file://" to Chromium, though `URL` calls it "null".
  const origin = page.protocol === "file:" ? "file://" : page.origin;
  await window.session.clearStorageData({ origin, storages: ["indexdb"] });
}

/** window.atlas.pageCopy (preload/edges/page-copy.ts). */
export function answerPageCopy(): void {
  answer(pageCopyEdge, { erase: (event) => erasePageCopy(event.sender) });
}
