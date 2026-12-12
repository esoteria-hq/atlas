import { test } from "node:test";
import assert from "node:assert/strict";
import { Module } from "node:module";
import { setImmediate } from "node:timers/promises";

class Directory {
  create() {}
  delete() {}
}
class File {
  constructor(
    _directory: Directory,
    readonly uri: string,
  ) {}
  create() {}
  async write(_text: string) {}
}
const sharing = { async shareAsync(_uri: string) {} };
for (const [name, exports] of Object.entries({
  "react-native": { Platform: { OS: "ios" } },
  "expo-crypto": { randomUUID: () => "temp" },
  "expo-file-system": { Directory, File, Paths: { cache: "cache" } },
  "expo-sharing": sharing,
})) {
  const native = new Module(name);
  native.exports = exports;
  native.loaded = true;
  require.cache[require.resolve(name)] = native;
}
const {
  shareJson,
}: typeof import("../src/export-file") = require("../src/export-file");

test("the iPhone share sheet gets a complete backup until dismissed", async (t) => {
  const write = Promise.withResolvers<void>();
  const dismiss = Promise.withResolvers<void>();
  let contents: string | undefined;
  t.mock.method(File.prototype, "write", async (text: string) => {
    await write.promise;
    contents = text;
  });
  const shared: { uri: string; contents?: string }[] = [];
  t.mock.method(sharing, "shareAsync", (uri: string) => {
    shared.push({ uri, contents });
    return dismiss.promise;
  });
  const cleanup = t.mock.method(Directory.prototype, "delete", () => {
    contents = undefined;
  });
  const backup = '{"ciphertext":"sealed"}';
  const pending = shareJson("atlas-vault-backup.json", backup);
  await setImmediate();
  assert.deepEqual(shared, []);
  assert.equal(cleanup.mock.callCount(), 0);
  write.resolve();
  await setImmediate();
  assert.deepEqual(shared, [
    { uri: "atlas-vault-backup.json", contents: backup },
  ]);
  assert.equal(contents, backup);
  dismiss.resolve();
  await pending;
  assert.equal(contents, undefined);
});

test("a failed data export cleans up and reports the error without sharing", async (t) => {
  const write = Promise.withResolvers<void>();
  t.mock.method(File.prototype, "write", () => write.promise);
  const share = t.mock.method(sharing, "shareAsync");
  const cleanup = t.mock.method(Directory.prototype, "delete");
  const pending = shareJson("Atlas.json", "{}");
  await setImmediate();
  assert.equal(cleanup.mock.callCount(), 0);
  const error = new Error("No space left");
  write.reject(error);
  await assert.rejects(pending, error);
  assert.equal(share.mock.callCount(), 0);
  assert.equal(cleanup.mock.callCount(), 1);
});
