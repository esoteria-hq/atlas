// A page copy's shelf in memory, as IndexedDB keeps it in the app: one saved read per query.
import type { CopyShelf, SavedRead } from "../../src/renderer/api/page-copy";

export function memoryShelf(): CopyShelf & { reads: Map<string, SavedRead> } {
  const reads = new Map<string, SavedRead>();
  return {
    reads,
    all: async () => [...reads.values()],
    put: async (read) => void reads.set(read.hash, read),
    drop: async (hashes) => hashes.forEach((hash) => reads.delete(hash)),
    clear: async () => reads.clear(),
  };
}
