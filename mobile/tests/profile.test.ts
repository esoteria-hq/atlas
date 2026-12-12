import { test } from "node:test";
import assert from "node:assert/strict";
import { createStorage, namespace } from "../src/cache";
import {
  saveProfile,
  revokeProfile,
  signOutProfile,
  forgetProfile,
  chooseProfile,
  profiles,
} from "../src/profiles";
const first = {
  id: "a",
  deviceId: "device1",
  name: "One",
  serverUrl: "https://atlas.esoteria.ai",
  kind: "cloud" as const,
  token: "one",
};

test("separate profile caches and request keys even on the same host", () => {
  const db = createStorage();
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

test("a confirmed sign-out removes only the requested profile after a switch", async () => {
  const db = createStorage();
  const other = { ...first, id: "b", deviceId: "device2", token: "two" };
  const fresh = { ...first, id: "c", deviceId: "device3", token: "three" };
  saveProfile(db, first);
  saveProfile(db, other);
  saveProfile(db, fresh);
  chooseProfile(db, first.id);
  namespace(db, first.id).set("draft", "private");
  namespace(db, fresh.id).set("draft", "keep");

  const leaving = signOutProfile(db, first, async () =>
    Response.json({ signed_out: 1 }),
  );
  chooseProfile(db, fresh.id);
  assert.equal(revokeProfile(db, first.id), undefined);
  assert.equal(namespace(db, first.id).get("draft"), "private");
  await leaving;

  assert.equal(namespace(db, first.id).get("draft"), null);
  assert.equal(namespace(db, fresh.id).get("draft"), "keep");
  assert.deepEqual(profiles(db), { active: fresh, saved: [other, fresh] });
});
