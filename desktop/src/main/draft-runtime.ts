// Draft IPC (read once, synchronously, for the first paint; saved asynchronously) and the
// renderer acknowledgement that all pending attachment copies are durable.
import { randomUUID } from "node:crypto";
import { join } from "node:path";
import { BrowserWindow } from "electron";
import { answer, tell } from "./answer";
import { updatesEdge } from "../preload/edges/updates";
import { draftsEdge } from "../preload/edges/drafts";
import type { DraftFile } from "../preload/drafts";
import { DraftStore, SaveNotAnswered } from "./drafts";
import { atlasHome } from "./atlas-home";

/** How long a page has to say it heard the ask to save: its preload answers at once. */
const HEARD_MS = 10_000;
/** How long a page that heard may take to save: copying a few large attachments to disk. */
const SAVING_MS = 2 * 60_000;

/** The returned request waits for this window to save its words and attachment copies. A refusal
 * rejects with its reason; a page that doesn't answer rejects with SaveNotAnswered, which a quit
 * goes on through (update-quit.ts). */
export function startDrafts(window: BrowserWindow): () => Promise<void> {
  const drafts = new DraftStore(join(atlasHome(), "drafts.json"));
  const message = (error: unknown) =>
    error instanceof Error ? error.message : "Drafts could not be saved.";
  answer(draftsEdge, {
    read: (event) => {
      if (event.sender !== window.webContents)
        return { drafts: {}, error: "Drafts belong to the main window." };
      try {
        return { drafts: drafts.read(), error: null };
      } catch (error) {
        return { drafts: {}, error: message(error) };
      }
    },
    setText: async (event, key: string, text: string) => {
      if (event.sender !== window.webContents) return "Drafts belong to the main window.";
      try {
        await drafts.setText(key, text);
        return null;
      } catch (error) {
        return message(error);
      }
    },
    setFiles: async (event, key: string, files: DraftFile[]) => {
      if (event.sender !== window.webContents) return "Drafts belong to the main window.";
      try {
        await drafts.setFiles(key, files);
        return null;
      } catch (error) {
        return message(error);
      }
    },
  });
  const asking = new Map<string, { heard(): void; answered(error: string | null): void }>();
  answer(updatesEdge, {
    preparing: (event, id: string) => {
      if (event.sender !== window.webContents) return;
      asking.get(id)?.heard();
    },
    prepared: (event, id: string, error: string | null) => {
      if (event.sender !== window.webContents) return;
      asking.get(id)?.answered(error);
    },
  });
  const saveDrafts = () =>
    new Promise<void>((resolve, reject) => {
      if (window.isDestroyed() || window.webContents.isDestroyed()) {
        reject(new Error("Atlas cannot save this window's drafts. Reopen it and try again."));
        return;
      }
      // A page whose process is gone took what it hadn't saved with it; what it saved is on disk.
      if (window.webContents.isCrashed()) {
        resolve();
        return;
      }
      const id = randomUUID();
      const giveUp = () => {
        asking.delete(id);
        reject(new SaveNotAnswered("Drafts have not finished saving. Try again in a moment."));
      };
      // The preload says at once that it heard (preload/edges/updates.ts): a page that hasn't
      // is hung.
      let timeout = setTimeout(giveUp, HEARD_MS);
      asking.set(id, {
        heard: () => {
          clearTimeout(timeout);
          timeout = setTimeout(giveUp, SAVING_MS);
        },
        answered: (error) => {
          clearTimeout(timeout);
          asking.delete(id);
          if (error) reject(new Error(error));
          else resolve();
        },
      });
      tell(window.webContents, updatesEdge.channels.prepare, id);
    });
  return saveDrafts;
}
