// The client's request keys, kept so a reload or another window sends an intent under its first
// key.
import type { KeyStore } from "../../shared/request-keys";
import { keep, readKept } from "./kept";

const REQUEST_KEYS = "atlas.request-keys";

export const keptRequestKeys: KeyStore = {
  read: () => readKept(REQUEST_KEYS),
  write: (value) => keep(REQUEST_KEYS, value),
};
