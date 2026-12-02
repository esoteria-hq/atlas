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
  { query, limit, cursor, vault_id }: ObsidianSearchParams,
): Promise<ObsidianSearchResult> {
  if (!Number.isInteger(limit) || limit < 1 || limit > 50)
    throw new DeviceRefused("bad_request", "Search for 1 to 50 notes at a time.");
  const root = await selectedVault(ports, vault_id);
  const terms = plainQuotes(query.toLowerCase()).split(/\s+/).filter(Boolean);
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
      // Folding quotes keeps every character's place, so a match's place is one in `text` too.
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
