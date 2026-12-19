// On-demand Markdown notes in the selected local vault, confined to that vault on Mac and Windows.
import { lstat, readdir } from "node:fs/promises";
import { basename, join } from "node:path";
import type {
  ObsidianFound,
  ObsidianSearchParams,
  ObsidianSearchResult,
} from "../../contract/generated";
import { type DeviceHandlers, DeviceRefused } from "../device/asks";
import { plainQuotes } from "../plain-quotes";

import { recoverNotes } from "./recover";
import { hiddenAttributes, hiddenForAsk } from "./hidden";
import { writeNote } from "./write";

import { fingerprint, notePath, readNote, selectedVault, SKIP, type VaultPorts } from "./vault";

const SCAN_PAGE = 2000;
type Handlers = Pick<DeviceHandlers, "obsidian.search" | "obsidian.read" | "obsidian.write">;

/** Serialize this vault's asks so reads cannot recover a publication that is still in progress. */
export function obsidian(ports: VaultPorts): Handlers {
  let pending: Promise<unknown> = Promise.resolve();
  const serially = <T>(operation: (ask: VaultPorts) => Promise<T>): Promise<T> => {
    const next = pending.then(() =>
      operation({ ...ports, hidden: ports.hidden ?? hiddenForAsk() }),
    );
    pending = next.catch(() => undefined);
    return next;
  };
  return {
    "obsidian.write": (params) => serially((ask) => writeNote(ask, params)),
    "obsidian.search": (params) => serially((ask) => search(ask, params)),
    "obsidian.read": ({ path, vault_id }) =>
      serially(async (ask) => {
        const root = await selectedVault(ask, vault_id);
        const content = (await readNote(root, path, ask)).text;
        return {
          vault_id: fingerprint(root),
          vault: basename(root),
          path,
          text: content,
          fingerprint: fingerprint(content),
        };
      }),
  };
}

async function* paths(root: string, ports: VaultPorts, below = ""): AsyncGenerator<string> {
  if (await (ports.hidden ?? hiddenAttributes)([join(root, below)])) return;
  await recoverNotes(join(root, below));
  const entries = (await readdir(join(root, below), { withFileTypes: true })).sort((a, b) =>
    (a.isDirectory() ? a.name + "/" : a.name) < (b.isDirectory() ? b.name + "/" : b.name) ? -1 : 1,
  );
  for (const entry of entries) {
    if (entry.name.startsWith(".") || SKIP.has(entry.name) || entry.isSymbolicLink()) continue;
    const path = below ? `${below}/${entry.name}` : entry.name;
    if (entry.isDirectory()) yield* paths(root, ports, path);
    else if (entry.isFile() && path.toLowerCase().endsWith(".md")) yield path;
  }
}

async function search(
  ports: VaultPorts,
  { query, limit, cursor, vault_id, modified_after }: ObsidianSearchParams,
): Promise<ObsidianSearchResult> {
  if (!Number.isInteger(limit) || limit < 1 || limit > 50)
    throw new DeviceRefused("bad_request", "Search for 1 to 50 notes at a time.");
  const root = await selectedVault(ports, vault_id);
  const terms = plainQuotes(query.toLowerCase()).split(/\s+/).filter(Boolean);
  if (modified_after) {
    const afterMs = Date.parse(modified_after);
    if (Number.isNaN(afterMs))
      throw new DeviceRefused("bad_request", "modified_after must be an ISO 8601 timestamp.");
    const matched: ObsidianFound[] = [];
    let seen = 0;
    let truncated = false;
    for await (const path of paths(root, ports)) {
      if (seen >= SCAN_PAGE) {
        truncated = true;
        break;
      }
      seen += 1;
      try {
        const info = await lstat(await notePath(root, path, ports));
        if (info.mtimeMs < afterMs) continue;
        const text = (await readNote(root, path, ports)).text;
        const haystack = plainQuotes(`${path}\n${text}`.toLowerCase());
        if (!terms.every((term) => haystack.includes(term))) continue;
        const at = terms.length
          ? Math.max(0, plainQuotes(text.toLowerCase()).indexOf(terms[0] ?? "") - 60)
          : 0;
        matched.push({
          path,
          modified: info.mtime.toISOString(),
          snippet: text.slice(at, at + 300),
        });
      } catch (error) {
        if (error instanceof DeviceRefused && error.code === "bad_request") continue;
        throw error;
      }
    }
    matched.sort((a, b) => b.modified.localeCompare(a.modified));
    return {
      vault_id: fingerprint(root),
      vault: basename(root),
      notes: matched.slice(0, limit),
      more: matched.length > limit || truncated,
      next_cursor: null,
    };
  }
  const notes: ObsidianFound[] = [];
  let seen = 0;
  let last: string | null = null;
  let more = false;
  for await (const path of paths(root, ports)) {
    if (cursor && path <= cursor) continue;
    if (seen >= SCAN_PAGE || notes.length >= limit) {
      more = true;
      break;
    }
    seen += 1;
    last = path;
    try {
      const text = (await readNote(root, path, ports)).text;
      const haystack = plainQuotes(`${path}\n${text}`.toLowerCase());
      if (!terms.every((term) => haystack.includes(term))) continue;
      const at = Math.max(0, plainQuotes(text.toLowerCase()).indexOf(terms[0] ?? "") - 60);
      const info = await lstat(await notePath(root, path, ports));
      notes.push({ path, modified: info.mtime.toISOString(), snippet: text.slice(at, at + 300) });
    } catch (error) {
      if (error instanceof DeviceRefused && error.code === "bad_request") continue;
      throw error;
    }
  }
  return {
    vault_id: fingerprint(root),
    vault: basename(root),
    notes,
    more,
    next_cursor: more ? last : null,
  };
}
