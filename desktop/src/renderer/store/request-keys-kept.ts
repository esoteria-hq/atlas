// The Client's request keys, kept in localStorage so a reload or another window sends an intent
// under the key it already went under (shared/request-keys.ts). The one owner of its key
// (stored-values.json).
import type { KeyStore } from "../../shared/request-keys";
import { keep, readKept } from "./kept";

const REQUEST_KEYS = "atlas.request-keys";

export const keptRequestKeys: KeyStore = {
  read: () => readKept(REQUEST_KEYS),
  write: (value) => keep(REQUEST_KEYS, value),
};
