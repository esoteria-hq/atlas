import { test } from "node:test";
import assert from "node:assert/strict";
import { createStorage, namespace } from "../src/cache";
import {
  saveProfile,
  forgetProfile,
  chooseProfile,
  profiles,
} from "../src/profiles";
test("separate profile caches and request keys even on the same host", () => {
  const db = createStorage();
  const first = {
    id: "a",
    deviceId: "device1",
    name: "One",
    serverUrl: "https://atlas.esoteria.ai",
    kind: "cloud" as const,
    token: "one",
  };
  saveProfile(db, first);
  const a = namespace(db, "a");
  a.set("draft", "private");
  a.set("keys", "held");
  saveProfile(db, { ...first, id: "ab", deviceId: "device2", token: "two" });
  const b = namespace(db, "ab");
  assert.equal(b.get("draft"), null);
  b.set("keys", "other");
  assert.equal(profiles(db).active?.token, "two");
  chooseProfile(db, "a");
  assert.equal(profiles(db).active?.token, "one");
  forgetProfile(db, "a");
  assert.equal(profiles(db).active, null);
  assert.equal(a.get("draft"), null);
  assert.equal(a.get("keys"), null);
  assert.equal(b.get("keys"), "other");
  assert.throws(() => chooseProfile(db, "a"));
  assert.equal(profiles(db).saved.length, 1);
});
