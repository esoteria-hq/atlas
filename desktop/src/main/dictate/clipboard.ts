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

export type ClipboardSnapshot<Item = unknown> =
  { kind: "items"; items: Item[] } | { kind: "unrestorable" };

/** Wraps Electron's clipboard module so delivery can snapshot and restore around synthetic paste. */
export function createElectronClipboard<Data, Item extends ReadableClipboardItem<Data>>(
  api: ElectronClipboardApi<Data, Item>,
  makeItem: (data: Record<string, Data>) => Item,
): ClipboardPort<ClipboardSnapshot<Item>> {
  return {
    snapshot: async () => {
      const items = await api.read();
      const saved = await Promise.all(
        items.map(async (item) => {
          const data: Record<string, Data> = {};
          for (const type of item.types) data[type] = await item.getType(type);
          return makeItem(data);
        }),
      );
      return { kind: "items", items: saved };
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
