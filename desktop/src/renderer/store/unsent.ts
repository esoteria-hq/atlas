// Unsent text and attachment copies survive both navigation and desktop update restarts. Words
// show at once and reach the disk once typing pauses (SAVE_PAUSE_MS a box), or sooner when the box
// is left, the window hides or closes, or the words are sent. A deleted chat's draft goes with it,
// and every draft goes at Sign out or when this computer is signed out elsewhere.
import { map } from "nanostores";
import type { DraftBridge, DraftFile } from "../../preload/drafts";
import { keyedTimers } from "../lib/timers";

const NEW_SESSION = "new";
/** How long typing pauses before a box's words are saved. */
export const SAVE_PAUSE_MS = 400;

export interface Unsent {
  get(sessionId: string | null): string;
  set(sessionId: string | null, text: string): void;
  files(sessionId: string | null): File[];
  setFiles(sessionId: string | null, files: File[]): void;
  /** Puts back the words of a message Atlas never read, as Grok Bot recovers a refused send's
   * draft without overwriting the current one: only into an empty box, telling `onRecovered`.
   * False when the box already holds words or files, which stay as they are. */
  recover(sessionId: string, text: string): boolean;
  /** Told each session whose box `recover` filled; returns the unsubscribe. */
  onRecovered(listener: (sessionId: string) => void): () => void;
  /** Forgets one box's words and files, on screen and on disk (a deleted chat's). */
  forget(sessionId: string | null): void;
  /** Forgets every box's words and files; resolves once that reached the disk. */
  clear(): Promise<void>;
  /** Saves every box's words still waiting for typing to pause, now. */
  saveText(): void;
  flush(): Promise<void>;
  hold(): void;
  resume(): void;
}

/** Text and attachment bytes are both on disk once flush resolves. */
export function createUnsent(persistence?: DraftBridge): Unsent {
  const loaded = persistence?.read();
  const drafts = loaded?.drafts ?? {};
  const $unsent = map<Record<string, string>>(
    Object.fromEntries(Object.entries(drafts).map(([key, draft]) => [key, draft.text])),
  );
  const $files = map<Record<string, File[]>>(
    Object.fromEntries(
      Object.entries(drafts).map(([key, draft]) => [
        key,
        draft.files.map(
          (file) =>
            new File([Uint8Array.from(file.bytes).buffer], file.name, {
              type: file.type,
              lastModified: file.modified,
            }),
        ),
      ]),
    ),
  );
  const key = (sessionId: string | null) => sessionId ?? NEW_SESSION;
  const errors = new Map<string, string>();
  let pending = Promise.resolve();
  let textPending = Promise.resolve();
  let held = false;
  const waiting = new Map<string, string>();
  const pauses = keyedTimers<string>();
  const saveNow = (name: string) => {
    const text = waiting.get(name);
    if (text === undefined || !persistence) return;
    pauses.cancel(name);
    waiting.delete(name);
    // Sent now, so saves reach main in the order typed; main writes them in that order.
    const saved = persistence.setText(name, text).then(
      (error) => remember("text:" + name, error),
      (error: unknown) =>
        remember(
          "text:" + name,
          error instanceof Error ? error.message : "Drafts could not be saved.",
        ),
    );
    textPending = textPending.then(() => saved);
  };
  const saveText = () => {
    for (const name of [...waiting.keys()]) saveNow(name);
  };
  const remember = (key: string, error: string | null) => {
    if (error) errors.set(key, error);
    else errors.delete(key);
  };
  const setText = (name: string, text: string) => {
    if (held) return;
    $unsent.setKey(name, text);
    if (!persistence) return;
    waiting.set(name, text);
    pauses.start(name, SAVE_PAUSE_MS, () => saveNow(name));
  };
  const setFiles = (name: string, files: File[]) => {
    if (held) return;
    $files.setKey(name, files);
    if (!persistence) return;
    pending = pending
      .then(async () => {
        const saved = await Promise.all(files.map(copyFile));
        remember("files:" + name, await persistence.setFiles(name, saved));
      })
      .catch((error: unknown) =>
        remember(
          "files:" + name,
          error instanceof Error ? error.message : "Attachments could not be saved.",
        ),
      );
  };
  const forget = (name: string) => {
    setText(name, "");
    setFiles(name, []);
  };
  /** Resolves once every save sent so far, and any sent while waiting, is done. */
  const saved = async () => {
    saveText();
    let tail: Promise<void>;
    let textTail: Promise<void>;
    do {
      tail = pending;
      textTail = textPending;
      await Promise.all([tail, textTail]);
    } while (tail !== pending || textTail !== textPending);
  };
  const recovered = new Set<(sessionId: string) => void>();
  const unsent: Unsent = {
    get: (sessionId) => $unsent.get()[key(sessionId)] ?? "",
    recover: (sessionId, text) => {
      const name = key(sessionId);
      if (held || ($unsent.get()[name] ?? "") !== "" || ($files.get()[name] ?? []).length > 0)
        return false;
      setText(name, text);
      for (const listener of recovered) listener(sessionId);
      return true;
    },
    onRecovered: (listener) => {
      recovered.add(listener);
      return () => recovered.delete(listener);
    },
    hold: () => {
      held = true;
    },
    resume: () => {
      held = false;
    },
    set: (sessionId, text) => setText(key(sessionId), text),
    saveText,
    files: (sessionId) => $files.get()[key(sessionId)] ?? [],
    setFiles: (sessionId, files) => setFiles(key(sessionId), files),
    forget: (sessionId) => forget(key(sessionId)),
    clear: async () => {
      const names = new Set([...Object.keys($unsent.get()), ...Object.keys($files.get())]);
      for (const name of names) forget(name);
      await saved();
    },
    flush: async () => {
      await saved();
      const error = loaded?.error ?? errors.values().next().value;
      if (error) throw new Error(error);
    },
  };
  current = unsent;
  return unsent;
}

/** The main window's unsent drafts, which Sign out forgets. */
let current: Unsent | null = null;

/** Forgets every unsent draft the window keeps, words and files, on screen and on disk: what the
 * user typed leaves this computer with them, as their page copy does (`forgetPageCopy`). */
export async function forgetUnsent(): Promise<void> {
  await current?.clear();
}

/** Saves the words still waiting whenever the rep leaves a box, the window hides or it closes;
 * returns the unsubscribe, which saves them too. */
export function saveTextOnLeave(unsent: Unsent): () => void {
  const save = () => unsent.saveText();
  const hidden = () => {
    if (document.visibilityState === "hidden") save();
  };
  window.addEventListener("focusout", save);
  window.addEventListener("beforeunload", save);
  document.addEventListener("visibilitychange", hidden);
  return () => {
    window.removeEventListener("focusout", save);
    window.removeEventListener("beforeunload", save);
    document.removeEventListener("visibilitychange", hidden);
    save();
  };
}

function copyFile(file: File): Promise<DraftFile> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error("An attachment could not be saved."));
    reader.onload = () => {
      if (!(reader.result instanceof ArrayBuffer)) {
        reject(new Error("An attachment could not be saved."));
        return;
      }
      resolve({
        name: file.name,
        type: file.type,
        modified: file.lastModified,
        bytes: new Uint8Array(reader.result),
      });
    };
    reader.readAsArrayBuffer(file);
  });
}
