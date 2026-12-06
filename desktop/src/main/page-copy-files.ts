// The page copy's files: IndexedDB keeps a cleared record's words in its files until it compacts,
// and only Chromium's own clear deletes the files.
import type { Session } from "electron";
import { pageCopyEdge } from "../preload/edges/page-copy";
import { answer } from "./answer";

interface PageWindow {
  getURL(): string;
  session: Pick<Session, "clearStorageData">;
}

export async function erasePageCopy(window: PageWindow): Promise<void> {
  const page = new URL(window.getURL());
  // A file page's origin is "file://" to Chromium, though `URL` calls it "null".
  const origin = page.protocol === "file:" ? "file://" : page.origin;
  await window.session.clearStorageData({ origin, storages: ["indexdb"] });
}

export function answerPageCopy(): void {
  answer(pageCopyEdge, { erase: (event) => erasePageCopy(event.sender) });
}
