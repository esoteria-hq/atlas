// Apple Notes on this Mac, read at the moment the engine asks (old Atlas
// packages/integrations/src/applenotes.ts and apps/desktop/src/main/notes-reader.ts).
import type { NoteFound, NoteRef, NoteText } from "../../contract/generated";
import { isRecord, isString, readJson } from "../../shared/narrow";
import { type DeviceHandlers, DeviceRefused } from "../device/asks";
import { escapeHtml } from "../escape-html";
import { type ScriptRun, scriptRefusal } from "../osascript";
import { quoteSpellings } from "../plain-quotes";
import { NOTES_SCRIPTS } from "./scripts";
import {
  type NoteStoreOpen,
  noteStoreAccess,
  noteStoreDb,
  readNoteStore,
  searchNoteStore,
} from "./store";

export { NOTES_SCRIPTS, noteStoreDb };

const MAX_WORDS = 8;

/** Plain words as a note's HTML: a block a line (an empty line kept), nothing in them markup. */
export function noteHtml(text: string): string {
  return text
    .split(/\r?\n/)
    .map((line) => (line.trim() ? `<div>${escapeHtml(line)}</div>` : "<div><br></div>"))
    .join("");
}

type NotesHandlers = Pick<
  DeviceHandlers,
  "notes.search" | "notes.read" | "notes.create" | "notes.append"
>;

export function appleNotes(run: ScriptRun, openStore?: NoteStoreOpen): NotesHandlers {
  const script = async (name: keyof typeof NOTES_SCRIPTS, ...args: string[]) => {
    // osascript reads options after the script too: `--` keeps a model-chosen value from being one.
    const done = await run(["-l", "JavaScript", "-e", NOTES_SCRIPTS[name], "--", ...args]);
    if (done.code !== 0) throw refusedBy(done.stderr);
    const answer = readJson(done.stdout);
    if (!isRecord(answer)) throw unreadable();
    return answer;
  };
  return {
    "notes.search": async ({ query, limit }) => {
      const words = query.toLowerCase().split(/\s+/).filter(Boolean).slice(0, MAX_WORDS);
      const spelledWords = words.map(quoteSpellings);
      if (openStore) {
        const direct = searchNoteStore(openStore, spelledWords, limit);
        if (direct !== null) return direct;
      }
      const spelled = JSON.stringify(spelledWords);
      const answer = await script("search", spelled, String(limit));
      const { notes, more } = answer;
      if (!Array.isArray(notes) || typeof more !== "boolean") throw unreadable();
      const found = notes.map(noteFoundOf);
      if (!found.every((note) => note !== null)) throw unreadable();
      return { notes: found, more };
    },
    "notes.read": async ({ id }) => {
      if (openStore) {
        const direct = readNoteStore(openStore, id);
        if (direct !== null) {
          if ("refused" in direct) {
            if (direct.refused === "locked") {
              throw new DeviceRefused(
                "locked",
                `“${direct.title}” is locked in Notes, so Atlas can't read it.`,
              );
            }
            throw new DeviceRefused("not_found", "That note isn't in Notes on this Mac any more.");
          }
          return direct;
        }
      }
      const answer = await script("read", id);
      if (answer["refused"] === "locked") {
        throw new DeviceRefused(
          "locked",
          `“${String(answer["title"])}” is locked in Notes, so Atlas can't read it.`,
        );
      }
      if (answer["refused"] === "not_found") {
        throw new DeviceRefused("not_found", "That note isn't in Notes on this Mac any more.");
      }
      const note = noteTextOf(answer["note"]);
      if (!note) throw unreadable();
      return { note };
    },
    "notes.create": async ({ title, text, folder }) => {
      const body = `<h1>${escapeHtml(title)}</h1>${noteHtml(text)}`;
      const answer = await script("create", title, body, folder ?? "");
      if (answer["refused"] === "no_folder") {
        throw new DeviceRefused("not_found", `There's no folder named “${folder}” in Notes.`);
      }
      if (answer["refused"] === "shared_folder") {
        throw new DeviceRefused(
          "bad_request",
          `“${String(answer["folder"])}” is shared with other people, so Atlas didn't make the` +
            " note there. Pick a folder that isn't shared.",
        );
      }
      const created = noteRefOf(answer["created"]);
      if (!created) throw unreadable();
      return { created };
    },
    "notes.append": async ({ id, text, private_only }) => {
      const answer = await script(
        "append",
        id,
        noteHtml(text),
        private_only ? "private_only" : "any",
      );
      const title = String(answer["title"]);
      if (answer["refused"] === "not_found") {
        throw new DeviceRefused("not_found", "That note isn't in Notes on this Mac any more.");
      }
      if (answer["refused"] === "locked") {
        throw new DeviceRefused(
          "locked",
          `“${title}” is locked in Notes, so Atlas can't add to it.`,
        );
      }
      if (answer["refused"] === "would_lose") {
        throw new DeviceRefused(
          "failed",
          `“${title}” holds attachments, a table or a list that adding to it could change, so` +
            " Atlas left it as it is. Save the words as a new note instead.",
        );
      }
      const note = noteRefOf(answer["note"]);
      const appended = answer["appended"];
      if (!note || typeof appended !== "boolean") throw unreadable();
      return { note, appended };
    },
  };
}

/** Whether Atlas may control or read Notes: checks NoteStore.sqlite first so granted Full Disk
 * Access never launches Notes.app, falling back to macOS's Automation prompt. */
export async function notesAccess(
  run: ScriptRun,
  openStore?: NoteStoreOpen,
): Promise<"allowed" | "needs_permission"> {
  if (openStore && noteStoreAccess(openStore)) return "allowed";
  const done = await run(["-l", "JavaScript", "-e", NOTES_SCRIPTS.probe]);
  if (done.code === 0) return "allowed";
  return refusedBy(done.stderr).code === "no_permission" ? "needs_permission" : "allowed";
}

function unreadable(): DeviceRefused {
  return new DeviceRefused("failed", "Notes couldn't do it: its answer couldn't be read");
}

const isSharing = (value: unknown): value is boolean | null =>
  value === null || typeof value === "boolean";

function noteRefOf(value: unknown): NoteRef | null {
  if (!isRecord(value)) return null;
  const { id, title, folder, account, shared } = value;
  if (!isString(id) || !isString(title) || !isString(folder) || !isString(account)) return null;
  return isSharing(shared) ? { id, title, folder, account, shared } : null;
}

function noteFoundOf(value: unknown): NoteFound | null {
  const ref = noteRefOf(value);
  if (!ref || !isRecord(value)) return null;
  const { modified, snippet, locked } = value;
  if (!isString(modified) || !isString(snippet) || typeof locked !== "boolean") return null;
  return { ...ref, modified, snippet, locked };
}

function noteTextOf(value: unknown): NoteText | null {
  const ref = noteRefOf(value);
  if (!ref || !isRecord(value)) return null;
  const { modified, text } = value;
  return isString(modified) && isString(text) ? { ...ref, modified, text } : null;
}

function refusedBy(stderr: string): DeviceRefused {
  return scriptRefusal(stderr, "Notes", "Notes couldn't do it");
}
