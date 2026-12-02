// Durable unsent text and attachment copies; only main reads the rep's draft file. The text lives
// in drafts.json, each attachment's bytes in a file of its own beside it (drafts/<sha256>.bin), so
// saving words never reads, checks or writes an attachment.
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { mkdir, readdir, rename, rm, writeFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import type { DraftFile, DraftSnapshot } from "../preload/drafts";
import { errorCode, isRecord, readJson } from "../shared/narrow";

/** An attachment as drafts.json names it: its bytes in a `blob` file, or inline (`bytes`, base64)
 * as a file written before attachments moved out carries them until its next save. */
type SavedFile = Omit<DraftFile, "bytes"> & ({ blob: string } | { bytes: string });
interface SavedDraft {
  text: string;
  files: SavedFile[];
}
/** A Map, so a draft key such as `__proto__` is only ever a key. */
type SavedDrafts = Map<string, SavedDraft>;

const BLOB = /^[0-9a-f]{64}\.bin$/;
const UNREADABLE =
  "Saved drafts could not be read. Atlas will keep running, but cannot restart to update.";

/** The main window didn't answer main's ask to save its drafts: its page is hung, so what it hasn't
 * saved already it can't save now (main/draft-runtime.ts). */
export class SaveNotAnswered extends Error {}

export class DraftStore {
  /** The drafts as last read or changed; read from disk once. */
  private saved: SavedDrafts | null = null;
  /** Every write waits for the one before it, so the file on disk is always the latest. */
  private writing: Promise<void> = Promise.resolve();
  private readonly blobs: string;

  constructor(private readonly path: string) {
    this.blobs = join(dirname(path), "drafts");
  }

  /** Every draft with its attachments' bytes; throws when the file or an attachment is damaged. */
  read(): DraftSnapshot {
    const saved = this.load();
    return Object.fromEntries(
      [...saved].map(([key, draft]) => [
        key,
        { text: draft.text, files: draft.files.map((file) => this.fileOf(file)) },
      ]),
    );
  }

  /** Resolves once the words are on disk. A damaged file is never overwritten: it rejects. */
  setText(key: string, text: string): Promise<void> {
    if (typeof key !== "string" || typeof text !== "string")
      return Promise.reject(new Error("The draft is invalid."));
    let saved: SavedDrafts;
    try {
      saved = this.load();
    } catch (error) {
      return Promise.reject(error instanceof Error ? error : new Error(UNREADABLE));
    }
    saved.set(key, { text, files: saved.get(key)?.files ?? [] });
    return this.enqueue(() => this.write());
  }

  /** Resolves once the attachments' bytes and the draft naming them are on disk. */
  setFiles(key: string, files: DraftFile[]): Promise<void> {
    if (typeof key !== "string" || !Array.isArray(files))
      return Promise.reject(new Error("The attachments are invalid."));
    let saved: SavedDrafts;
    try {
      saved = this.load();
    } catch (error) {
      return Promise.reject(error instanceof Error ? error : new Error(UNREADABLE));
    }
    return this.enqueue(async () => {
      const kept: SavedFile[] = [];
      for (const file of files) {
        const { bytes, ...about } = file;
        kept.push({ ...about, blob: await this.writeBlob(bytes) });
      }
      saved.set(key, { text: saved.get(key)?.text ?? "", files: kept });
      await this.write();
      await this.dropUnnamedBlobs();
    });
  }

  private enqueue(work: () => Promise<void>): Promise<void> {
    const done = this.writing.then(work);
    this.writing = done.catch(() => undefined);
    return done;
  }

  private load(): SavedDrafts {
    if (this.saved) return this.saved;
    let text: string;
    try {
      text = readFileSync(this.path, "utf8");
    } catch (error) {
      if (errorCode(error) === "ENOENT") return (this.saved = new Map<string, SavedDraft>());
      throw error;
    }
    const saved = savedDraftsOf(readJson(text));
    if (!saved) throw new Error(UNREADABLE);
    return (this.saved = saved);
  }

  private fileOf(file: SavedFile): DraftFile {
    const about = { name: file.name, type: file.type, modified: file.modified };
    if ("bytes" in file)
      return { ...about, bytes: new Uint8Array(Buffer.from(file.bytes, "base64")) };
    try {
      return { ...about, bytes: new Uint8Array(readFileSync(join(this.blobs, file.blob))) };
    } catch {
      throw new Error(UNREADABLE);
    }
  }

  /** Inline attachments from before move out to their own files on the first write. */
  private async write(): Promise<void> {
    const saved = this.saved ?? new Map<string, SavedDraft>();
    for (const draft of saved.values())
      for (const [i, file] of draft.files.entries()) {
        if (!("bytes" in file)) continue;
        const { bytes, ...about } = file;
        draft.files[i] = { ...about, blob: await this.writeBlob(Buffer.from(bytes, "base64")) };
      }
    const kept = Object.fromEntries(
      [...saved].filter(([, draft]) => draft.text || draft.files.length),
    );
    await mkdir(dirname(this.path), { recursive: true, mode: 0o700 });
    const staged = this.path + ".tmp";
    await writeFile(staged, JSON.stringify(kept), { mode: 0o600 });
    await rename(staged, this.path);
  }

  private async writeBlob(bytes: Uint8Array): Promise<string> {
    const name = createHash("sha256").update(bytes).digest("hex") + ".bin";
    await mkdir(this.blobs, { recursive: true, mode: 0o700 });
    const staged = join(this.blobs, name + ".tmp");
    await writeFile(staged, bytes, { mode: 0o600 });
    await rename(staged, join(this.blobs, name));
    return name;
  }

  /** An attachment no draft names any more is removed with it. */
  private async dropUnnamedBlobs(): Promise<void> {
    const named = new Set(
      [...(this.saved?.values() ?? [])].flatMap((draft) =>
        draft.files.flatMap((file) => ("blob" in file ? [file.blob] : [])),
      ),
    );
    const present = await readdir(this.blobs).catch(() => [] as string[]);
    await Promise.all(
      present
        .filter((name) => BLOB.test(name) && !named.has(name))
        .map((name) => rm(join(this.blobs, name), { force: true })),
    );
  }
}

/** Every draft in the file, or null when any of it is damaged. */
function savedDraftsOf(data: unknown): SavedDrafts | null {
  if (!isRecord(data)) return null;
  const saved: SavedDrafts = new Map();
  for (const [key, draft] of Object.entries(data)) {
    if (!isRecord(draft) || typeof draft["text"] !== "string") return null;
    const files = draft["files"];
    if (!Array.isArray(files)) return null;
    const kept: SavedFile[] = [];
    for (const file of files) {
      const savedFile = savedFileOf(file);
      if (!savedFile) return null;
      kept.push(savedFile);
    }
    saved.set(key, { text: draft["text"], files: kept });
  }
  return saved;
}

function savedFileOf(file: unknown): SavedFile | null {
  if (!isRecord(file)) return null;
  const { name, type, modified, blob, bytes } = file;
  if (typeof name !== "string" || typeof type !== "string") return null;
  if (typeof modified !== "number" || !Number.isFinite(modified)) return null;
  if (typeof blob === "string") return BLOB.test(blob) ? { name, type, modified, blob } : null;
  if (typeof bytes === "string" && Buffer.from(bytes, "base64").toString("base64") === bytes)
    return { name, type, modified, bytes };
  return null;
}
