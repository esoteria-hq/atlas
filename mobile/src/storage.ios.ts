import {
  getItem,
  setItem,
  WHEN_UNLOCKED_THIS_DEVICE_ONLY,
} from "expo-secure-store";
import { getRandomBytes } from "expo-crypto";
import { openDatabaseSync } from "expo-sqlite";
import type { Storage } from "./cache";

export function openStorage(): Storage {
  const keyName = "atlas.mobile.database.v1";
  let key = getItem(keyName);
  if (!key) {
    key = Array.from(getRandomBytes(32), (b) =>
      b.toString(16).padStart(2, "0"),
    ).join("");
    setItem(keyName, key, {
      keychainAccessible: WHEN_UNLOCKED_THIS_DEVICE_ONLY,
    });
  }
  if (!/^[a-f0-9]{64}$/.test(key))
    throw new Error("Cannot unlock this installation.");
  const db = openDatabaseSync("atlas-phone.db");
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
      db.runSync("DELETE FROM items WHERE instr(id,?)=1", id + "/");
    },
  };
}
