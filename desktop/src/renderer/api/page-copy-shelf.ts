// The page copy's shelf in the app: IndexedDB, one record per read under its query's hash, stored
// as the browser clones it (dates and bytes survive). None where the window has no IndexedDB.
// Emptied, main deletes IndexedDB's files (`window.atlas.pageCopy`): IndexedDB keeps a cleared or
// overwritten record's words in them until it next compacts.
import type { CopyShelf } from "./page-copy";

const DATABASE = "atlas-page-copy";
const READS = "reads";

const done = <T>(request: IDBRequest<T>) =>
  new Promise<T>((resolve, reject) => {
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error ?? new Error("IndexedDB refused"));
  });

const finished = (transaction: IDBTransaction) =>
  new Promise<void>((resolve, reject) => {
    transaction.oncomplete = () => resolve();
    transaction.onerror = transaction.onabort = () =>
      reject(transaction.error ?? new Error("IndexedDB refused"));
  });

export function indexedDbShelf(): CopyShelf | null {
  if (typeof indexedDB === "undefined") return null;
  let opened: Promise<IDBDatabase> | null = null;
  const database = () => {
    opened ??= new Promise<IDBDatabase>((resolve, reject) => {
      const request = indexedDB.open(DATABASE, 1);
      request.onupgradeneeded = () => request.result.createObjectStore(READS, { keyPath: "hash" });
      request.onsuccess = () => {
        // Closed under it when main deletes the files: the next write opens the database afresh.
        request.result.onclose = () => (opened = null);
        resolve(request.result);
      };
      request.onerror = () => reject(request.error ?? new Error("IndexedDB refused"));
    }).catch((error: unknown) => {
      opened = null;
      throw error;
    });
    return opened;
  };
  const change = async (work: (reads: IDBObjectStore) => void) => {
    const transaction = (await database()).transaction(READS, "readwrite");
    work(transaction.objectStore(READS));
    await finished(transaction);
  };
  return {
    all: async () => {
      const reads: IDBRequest<unknown[]> = (await database())
        .transaction(READS)
        .objectStore(READS)
        .getAll();
      return done(reads);
    },
    put: (read) => change((reads) => reads.put(read)),
    drop: (hashes) => change((reads) => hashes.forEach((hash) => reads.delete(hash))),
    clear: async () => {
      const erase = window.atlas.pageCopy?.erase;
      if (!erase) return change((reads) => reads.clear());
      const closing = opened;
      opened = null;
      (await closing?.catch(() => null))?.close();
      await erase();
    },
  };
}
