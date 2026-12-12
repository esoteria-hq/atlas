import { File, Paths } from "expo-file-system";
import { recordingName } from "./day/recording-file";
import {
  getItem,
  setItem,
  WHEN_UNLOCKED_THIS_DEVICE_ONLY,
} from "expo-secure-store";
import { getRandomValues, randomUUID } from "expo-crypto";
import { openDatabaseSync } from "expo-sqlite";
import type { Storage } from "./cache";

export function openStorage(): Storage {
  const keyName = "atlas.mobile.database.v1";
  let key = getItem(keyName);
  if (!key) {
    key = Array.from(getRandomValues(new Uint8Array(32)), (b) =>
      b.toString(16).padStart(2, "0"),
    ).join("");
    setItem(keyName, key, {
      keychainAccessible: WHEN_UNLOCKED_THIS_DEVICE_ONLY,
    });
  }
  if (!/^[a-f0-9]{64}$/.test(key))
    throw new Error("Cannot unlock this installation.");
  const installKey = "atlas.mobile.installation.v1";
  let installation = getItem(installKey);
  if (!installation) {
    installation = randomUUID();
    setItem(installKey, installation, {
      keychainAccessible: WHEN_UNLOCKED_THIS_DEVICE_ONLY,
    });
  }
  if (!/^[a-f0-9-]{36}$/i.test(installation))
    throw new Error("Cannot identify this installation.");
  const db = openDatabaseSync("atlas-phone-" + installation + ".db");
  db.execSync(`PRAGMA key = "x'${key}'";`);
  if (!db.getFirstSync("PRAGMA cipher_version")) {
    db.closeSync();
    throw new Error("This build of Atlas needs encrypted storage.");
  }
  db.execSync(
    "PRAGMA secure_delete=ON; CREATE TABLE IF NOT EXISTS items (id TEXT PRIMARY KEY, value TEXT NOT NULL)",
  );
  return {
    get: (id) =>
      db.getFirstSync<{ value: string }>(
        "SELECT value FROM items WHERE id=?",
        id,
      )?.value ?? null,
    set: (id, value) => {
      if (value === null) db.runSync("DELETE FROM items WHERE id=?", id);
      else db.runSync("INSERT OR REPLACE INTO items VALUES (?,?)", id, value);
    },
    removeProfile: (id) => {
      const pending = db.getFirstSync<{ value: string }>(
        "SELECT value FROM items WHERE id=?",
        id + "/recording.pending",
      );
      const name = recordingName(pending?.value ?? null, Paths.cache.uri);
      if (name) {
        try {
          const audio = new File(Paths.cache, "ExpoAudio", name);
          if (audio.exists) audio.delete();
        } catch {
          /* A missing cache file must never prevent revocation. */
        }
      }
      db.runSync("DELETE FROM items WHERE instr(id,?)=1", id + "/");
    },
  };
}
