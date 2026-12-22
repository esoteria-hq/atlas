// Read-only SQLite access to Apple Notes' NoteStore.sqlite so searching, reading, and probing
// permissions never send Apple Events that launch Notes.app.
import { homedir } from "node:os";
import { join } from "node:path";
import { DatabaseSync } from "node:sqlite";
import { gunzipSync } from "node:zlib";
import type { NoteFound, NoteText } from "../../contract/generated";

const NOTE_STORE_DB = join(
  homedir(),
  "Library",
  "Group Containers",
  "group.com.apple.notes",
  "NoteStore.sqlite",
);

const APPLE_EPOCH_MS = Date.UTC(2001, 0, 1);
const CORE_DATA_NOTE_ID = /^x-coredata:\/\/([^/]+)\/ICNote\/p(\d+)$/;
const MAX_FOLDER_DEPTH = 12;

export type NoteStoreOpen = () => DatabaseSync;

export const noteStoreDb: NoteStoreOpen = () => new DatabaseSync(NOTE_STORE_DB, { readOnly: true });

type NoteStoreReadResult =
  { note: NoteText } | { refused: "locked"; title: string } | { refused: "not_found" };

interface Schema {
  uuid: string;
  noteEnt: number;
  folderEnt: number | null;
  accountEnt: number | null;
  accountExpr: string;
  modDateCol: string;
  hasSnippet: boolean;
  hasLocked: boolean;
  hasDeleted: boolean;
  hasFolderType: boolean;
  hasParent: boolean;
  hasShared: boolean;
  hasNoteData: boolean;
}

interface FolderRow {
  name: string;
  parentPk: number | null;
  accountPk: number | null;
  deleted: boolean;
  shared: boolean;
}

interface FolderInfo {
  name: string;
  account: string;
  deleted: boolean;
  shared: boolean;
}

function readVarint(buf: Uint8Array, offset: number): [number, number] | null {
  let result = 0;
  let shift = 0;
  let pos = offset;
  while (pos < buf.length && shift < 35) {
    const byte = buf[pos++];
    if (byte === undefined) return null;
    result += (byte & 0x7f) * 2 ** shift;
    if ((byte & 0x80) === 0) return [result, pos];
    shift += 7;
  }
  return null;
}

function protobufFields(buf: Uint8Array): Map<number, Uint8Array[]> {
  const fields = new Map<number, Uint8Array[]>();
  let pos = 0;
  while (pos < buf.length) {
    const tag = readVarint(buf, pos);
    if (!tag) break;
    const [key, next] = tag;
    pos = next;
    const field = Math.floor(key / 8);
    const wire = key & 7;
    if (wire === 0) {
      const val = readVarint(buf, pos);
      if (!val) break;
      pos = val[1];
    } else if (wire === 1) {
      if (pos + 8 > buf.length) break;
      pos += 8;
    } else if (wire === 2) {
      const len = readVarint(buf, pos);
      if (!len) break;
      const [size, start] = len;
      if (start + size > buf.length) break;
      const list = fields.get(field) ?? [];
      list.push(buf.subarray(start, start + size));
      fields.set(field, list);
      pos = start + size;
    } else if (wire === 5) {
      if (pos + 4 > buf.length) break;
      pos += 4;
    } else {
      break;
    }
  }
  return fields;
}

/** Extracts plain UTF-8 note text from a gzipped Apple Notes `ZICNOTEDATA.ZDATA` protobuf blob. */
function extractNoteText(zdata: Uint8Array | null): string | null {
  if (!zdata || zdata.length === 0) return null;
  let raw: Uint8Array;
  try {
    raw = zdata.length >= 2 && zdata[0] === 0x1f && zdata[1] === 0x8b ? gunzipSync(zdata) : zdata;
  } catch {
    return null;
  }
  const doc = protobufFields(raw).get(2)?.[0];
  if (!doc) return null;
  const note = protobufFields(doc).get(3)?.[0];
  if (!note) return null;
  const textBytes = protobufFields(note).get(2)?.[0];
  if (!textBytes) return null;
  return Buffer.from(textBytes).toString("utf8");
}

function asNumber(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function asString(value: unknown): string {
  return typeof value === "string" ? value : "";
}

function asBytes(value: unknown): Uint8Array | null {
  return value instanceof Uint8Array ? value : null;
}

function inspectSchema(db: DatabaseSync): Schema | null {
  const meta = db.prepare("SELECT Z_UUID AS uuid FROM Z_METADATA LIMIT 1").get();
  const uuid = meta && typeof meta.uuid === "string" && meta.uuid ? meta.uuid : null;
  if (!uuid) return null;

  const entities = new Map<string, number>();
  for (const row of db
    .prepare(
      "SELECT Z_ENT AS ent, Z_NAME AS name FROM Z_PRIMARYKEY WHERE Z_NAME IN ('ICNote', 'ICFolder', 'ICAccount')",
    )
    .all()) {
    const ent = asNumber(row.ent);
    const name = asString(row.name);
    if (ent !== null && name) entities.set(name, ent);
  }
  const noteEnt = entities.get("ICNote") ?? null;
  if (noteEnt === null) return null;

  const cols = new Set<string>();
  for (const row of db.prepare("PRAGMA table_info(ZICCLOUDSYNCINGOBJECT)").all()) {
    const name = asString(row.name);
    if (name) cols.add(name);
  }
  const accountCols = [...cols].filter((c) => /^ZACCOUNT\d*$/.test(c)).sort();
  const accountExpr =
    accountCols.length > 0 ? `COALESCE(${accountCols.map((c) => `o.${c}`).join(", ")})` : "NULL";
  const modDateCol = cols.has("ZMODIFICATIONDATE1")
    ? "ZMODIFICATIONDATE1"
    : cols.has("ZMODIFICATIONDATE")
      ? "ZMODIFICATIONDATE"
      : null;
  if (!modDateCol) return null;

  const hasNoteData =
    cols.has("ZNOTEDATA") &&
    db
      .prepare("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'ZICNOTEDATA' LIMIT 1")
      .get() !== undefined;

  return {
    uuid,
    noteEnt,
    folderEnt: entities.get("ICFolder") ?? null,
    accountEnt: entities.get("ICAccount") ?? null,
    accountExpr,
    modDateCol,
    hasSnippet: cols.has("ZSNIPPET"),
    hasLocked: cols.has("ZISPASSWORDPROTECTED"),
    hasDeleted: cols.has("ZMARKEDFORDELETION"),
    hasFolderType: cols.has("ZFOLDERTYPE"),
    hasParent: cols.has("ZPARENT"),
    hasShared: cols.has("ZSERVERSHAREDATA"),
    hasNoteData,
  };
}

function loadHierarchy(db: DatabaseSync, schema: Schema) {
  const accounts = new Map<number, string>();
  if (schema.accountEnt !== null) {
    for (const row of db
      .prepare("SELECT Z_PK AS pk, ZNAME AS name FROM ZICCLOUDSYNCINGOBJECT WHERE Z_ENT = ?")
      .all(schema.accountEnt)) {
      const pk = asNumber(row.pk);
      if (pk !== null) accounts.set(pk, asString(row.name));
    }
  }

  const folders = new Map<number, FolderRow>();
  if (schema.folderEnt !== null) {
    const sql = `
      SELECT o.Z_PK AS pk,
        o.ZTITLE2 AS name,
        ${schema.hasParent ? "o.ZPARENT" : "NULL"} AS parentPk,
        ${schema.accountExpr} AS accountPk,
        ${schema.hasFolderType ? "COALESCE(o.ZFOLDERTYPE, 0)" : "0"} AS folderType,
        ${schema.hasShared ? "CASE WHEN o.ZSERVERSHAREDATA IS NOT NULL THEN 1 ELSE 0 END" : "0"} AS shared
      FROM ZICCLOUDSYNCINGOBJECT o
      WHERE o.Z_ENT = ?`;
    for (const row of db.prepare(sql).all(schema.folderEnt)) {
      const pk = asNumber(row.pk);
      if (pk === null) continue;
      const name = asString(row.name);
      folders.set(pk, {
        name,
        parentPk: asNumber(row.parentPk),
        accountPk: asNumber(row.accountPk),
        deleted: asNumber(row.folderType) === 1 || name === "Recently Deleted",
        shared: asNumber(row.shared) === 1,
      });
    }
  }

  const folderInfo = (folderPk: number | null, fallbackAccountPk: number | null): FolderInfo => {
    const start = folderPk !== null ? folders.get(folderPk) : undefined;
    const name = start?.name ?? "";
    let account = "";
    let deleted = false;
    let shared = false;
    let curPk = folderPk;
    for (let depth = 0; depth < MAX_FOLDER_DEPTH && curPk !== null; depth++) {
      const folder = folders.get(curPk);
      if (!folder) break;
      if (folder.deleted) deleted = true;
      if (folder.shared) shared = true;
      if (!account && folder.accountPk !== null) {
        account = accounts.get(folder.accountPk) ?? "";
      }
      curPk = folder.parentPk;
    }
    if (!account && fallbackAccountPk !== null) {
      account = accounts.get(fallbackAccountPk) ?? "";
    }
    return { name, account, deleted, shared };
  };

  return { folderInfo };
}

function isoFromAppleSeconds(seconds: number | null): string {
  return new Date(APPLE_EPOCH_MS + Math.round((seconds ?? 0) * 1000)).toISOString();
}

function makeSnippet(text: string, words: string[][]): string {
  if (words.length === 0) {
    return text.slice(0, 240).replace(/\s+/g, " ").trim();
  }
  const lower = text.toLowerCase();
  let at = -1;
  for (const spellings of words) {
    for (const word of spellings) {
      at = lower.indexOf(word);
      if (at >= 0) break;
    }
    if (at >= 0) break;
  }
  const start = Math.max(0, at - 80);
  return text
    .slice(start, start + 240)
    .replace(/\s+/g, " ")
    .trim();
}

function matchesAllWords(haystack: string, words: string[][]): boolean {
  const lower = haystack.toLowerCase();
  return words.every((spellings) => spellings.some((word) => lower.includes(word)));
}

function withStore<T>(
  open: NoteStoreOpen,
  read: (db: DatabaseSync, schema: Schema) => T,
): T | null {
  let db: DatabaseSync;
  try {
    db = open();
  } catch {
    return null;
  }
  try {
    const schema = inspectSchema(db);
    if (!schema) return null;
    return read(db, schema);
  } catch {
    return null;
  } finally {
    db.close();
  }
}

/** Whether NoteStore.sqlite is readable on this Mac (Full Disk Access granted). */
export function noteStoreAccess(open: NoteStoreOpen): boolean {
  return withStore(open, () => true) === true;
}

/** Searches Apple Notes directly from NoteStore.sqlite; returns null to fall back to JXA. */
export function searchNoteStore(
  open: NoteStoreOpen,
  words: string[][],
  limit: number,
): { notes: NoteFound[]; more: boolean } | null {
  return withStore(open, (db, schema) => {
    const { folderInfo } = loadHierarchy(db, schema);
    const sql = `
      SELECT o.Z_PK AS pk,
        o.ZTITLE1 AS title,
        ${schema.hasSnippet ? "o.ZSNIPPET" : "''"} AS snippet,
        o.${schema.modDateCol} AS modDate,
        ${schema.hasLocked ? "COALESCE(o.ZISPASSWORDPROTECTED, 0)" : "0"} AS locked,
        ${schema.hasShared ? "CASE WHEN o.ZSERVERSHAREDATA IS NOT NULL THEN 1 ELSE 0 END" : "0"} AS shared,
        o.ZFOLDER AS folderPk,
        ${schema.accountExpr} AS accountPk,
        ${schema.hasNoteData ? "d.ZDATA" : "NULL"} AS zdata
      FROM ZICCLOUDSYNCINGOBJECT o
      ${schema.hasNoteData ? "LEFT JOIN ZICNOTEDATA d ON d.Z_PK = o.ZNOTEDATA" : ""}
      WHERE o.Z_ENT = ?
        ${schema.hasDeleted ? "AND COALESCE(o.ZMARKEDFORDELETION, 0) = 0" : ""}
      ORDER BY o.${schema.modDateCol} DESC, o.Z_PK DESC`;

    const notes: NoteFound[] = [];
    let more = false;
    for (const row of db.prepare(sql).all(schema.noteEnt)) {
      const pk = asNumber(row.pk);
      if (pk === null) continue;
      const info = folderInfo(asNumber(row.folderPk), asNumber(row.accountPk));
      if (info.deleted) continue;
      if (words.length === 0 && notes.length >= limit) {
        more = true;
        break;
      }

      const locked = asNumber(row.locked) === 1;
      const dbTitle = asString(row.title);
      const dbSnippet = asString(row.snippet);
      const zdata = locked ? null : asBytes(row.zdata);
      const text = locked ? null : extractNoteText(zdata);
      const title =
        dbTitle ||
        (text
          ?.split(/\r?\n/)
          .map((l) => l.trim())
          .find(Boolean) ??
          "");
      const searchable = locked ? title : `${title}\n${text ?? dbSnippet}`;
      if (words.length > 0 && !matchesAllWords(searchable, words)) continue;

      if (notes.length === limit) {
        more = true;
        break;
      }
      notes.push({
        id: `x-coredata://${schema.uuid}/ICNote/p${pk}`,
        title,
        folder: info.name,
        account: info.account,
        modified: isoFromAppleSeconds(asNumber(row.modDate)),
        snippet: locked ? "" : makeSnippet(text ?? dbSnippet, words),
        shared: asNumber(row.shared) === 1 || info.shared,
        locked,
      });
    }
    return { notes, more };
  });
}

/** Reads one note by its Core Data URI from NoteStore.sqlite; returns null to fall back to JXA. */
export function readNoteStore(open: NoteStoreOpen, id: string): NoteStoreReadResult | null {
  const match = CORE_DATA_NOTE_ID.exec(id);
  if (!match) return null;
  const [, requestedUuid, pkText] = match;
  const pk = Number(pkText);
  if (!Number.isSafeInteger(pk)) return null;

  return withStore(open, (db, schema) => {
    if (requestedUuid !== schema.uuid) return null;
    const { folderInfo } = loadHierarchy(db, schema);
    const sql = `
      SELECT o.Z_PK AS pk,
        o.ZTITLE1 AS title,
        o.${schema.modDateCol} AS modDate,
        ${schema.hasLocked ? "COALESCE(o.ZISPASSWORDPROTECTED, 0)" : "0"} AS locked,
        ${schema.hasDeleted ? "COALESCE(o.ZMARKEDFORDELETION, 0)" : "0"} AS deleted,
        ${schema.hasShared ? "CASE WHEN o.ZSERVERSHAREDATA IS NOT NULL THEN 1 ELSE 0 END" : "0"} AS shared,
        o.ZFOLDER AS folderPk,
        ${schema.accountExpr} AS accountPk,
        ${schema.hasNoteData ? "d.ZDATA" : "NULL"} AS zdata
      FROM ZICCLOUDSYNCINGOBJECT o
      ${schema.hasNoteData ? "LEFT JOIN ZICNOTEDATA d ON d.Z_PK = o.ZNOTEDATA" : ""}
      WHERE o.Z_ENT = ? AND o.Z_PK = ?
      LIMIT 1`;
    const row = db.prepare(sql).get(schema.noteEnt, pk);
    if (!row || asNumber(row.deleted) === 1) return { refused: "not_found" as const };
    const info = folderInfo(asNumber(row.folderPk), asNumber(row.accountPk));
    if (info.deleted) return { refused: "not_found" as const };

    const title = asString(row.title);
    if (asNumber(row.locked) === 1) return { refused: "locked" as const, title };

    const text = extractNoteText(asBytes(row.zdata));
    if (text === null) return null;
    return {
      note: {
        id,
        title:
          title ||
          (text
            .split(/\r?\n/)
            .map((l) => l.trim())
            .find(Boolean) ??
            ""),
        folder: info.name,
        account: info.account,
        modified: isoFromAppleSeconds(asNumber(row.modDate)),
        shared: asNumber(row.shared) === 1 || info.shared,
        text,
      },
    };
  });
}
