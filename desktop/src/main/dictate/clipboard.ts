// Electron clipboard adapter for dictation delivery: snapshots before pasting and restores after.
import type { ClipboardPort } from "./take";

export interface ReadableClipboardItem<Data = unknown> {
  readonly types: readonly string[];
  getType(type: string): Promise<Data>;
}

export interface ElectronClipboardApi<
  Data = unknown,
  Item extends ReadableClipboardItem<Data> = ReadableClipboardItem<Data>,
> {
  read(): Promise<Item[]>;
  readText(): Promise<string>;
  writeText(text: string): Promise<void>;
  write(items: Item[]): Promise<void>;
  clear(): void;
}

type ClipboardSnapshot<Item = unknown> =
  { kind: "items"; items: Item[] } | { kind: "unrestorable" };

async function snapshotItem<Data, Item extends ReadableClipboardItem<Data>>(
  item: Item,
  makeItem: (data: Record<string, Data>) => Item,
): Promise<Item | null> {
  const entries = await Promise.all(
    item.types.map(async (type): Promise<readonly [string, Data] | null> => {
      try {
        return [type, await item.getType(type)] as const;
      } catch {
        return null;
      }
    }),
  );
  const data: Record<string, Data> = {};
  for (const entry of entries) {
    if (entry !== null) data[entry[0]] = entry[1];
  }
  const types = Object.keys(data);
  if (types.length === 0) return null;
  try {
    return makeItem(data);
  } catch {
    // An exotic MIME type rejected by ClipboardItem should not drop readable ones beside it.
    const kept: Record<string, Data> = {};
    for (const type of types) {
      const value = data[type];
      if (value === undefined) continue;
      try {
        makeItem({ [type]: value });
        kept[type] = value;
      } catch {
        continue;
      }
    }
    if (Object.keys(kept).length === 0) return null;
    try {
      return makeItem(kept);
    } catch {
      return null;
    }
  }
}

/**
 * Wraps Electron's clipboard module so delivery can snapshot and restore around synthetic paste.
 */
export function createElectronClipboard<Data, Item extends ReadableClipboardItem<Data>>(
  api: ElectronClipboardApi<Data, Item>,
  makeItem: (data: Record<string, Data>) => Item,
): ClipboardPort<ClipboardSnapshot<Item>> {
  return {
    snapshot: async () => {
      const items = await api.read();
      if (items.length === 0) return { kind: "items", items: [] };
      const copies: (Item | null)[] = items.map(() => null);
      await Promise.all(
        items.map(async (item, index) => {
          copies[index] = await snapshotItem(item, makeItem);
        }),
      );
      const saved = copies.filter((copy): copy is Item => copy !== null);
      return saved.length > 0 ? { kind: "items", items: saved } : { kind: "unrestorable" };
    },
    readText: () => api.readText(),
    writeText: (text) => api.writeText(text),
    restore: async (saved) => {
      if (saved.kind === "unrestorable") return;
      if (saved.items.length > 0) await api.write(saved.items);
      else api.clear();
    },
  };
}
