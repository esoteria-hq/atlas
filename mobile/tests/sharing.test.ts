import { test } from "node:test";
import assert from "node:assert/strict";
import { createParams, sharingState, linkToSend } from "../src/sharing/model";

test("named access preserves people, skips duplicates and never makes an open link", () => {
  const file = "file-1";
  assert.deepEqual(
    createParams(file, {
      kind: "people",
      text: " Dana@acme.com, dana@acme.com;pat@team.org\n",
    }),
    { file_id: file, people: ["Dana@acme.com", "pat@team.org"] },
  );
  for (const text of [
    " ",
    " , ;",
    "not an address",
    "good@acme.com; @bad",
    "person@",
    "a@b@c",
    "a".repeat(252) + "@test.com",
  ]) {
    assert.throws(() => createParams(file, { kind: "people", text }), /email/);
  }
});
test("open links are temporary and restricted to the same options as Mac", () => {
  for (const days of [1, 7, 30])
    assert.deepEqual(createParams("file", { kind: "link", days }), {
      file_id: "file",
      expires_in_days: days,
    });
  for (const days of [0, 2, 91, Infinity])
    assert.throws(() => createParams("file", { kind: "link", days }));
});
test("a missing or blocked list never presents the file as private or opens link creation", () => {
  const list = { reachable: true, shares: [] };
  assert.equal(sharingState(true, undefined), "waiting");
  assert.equal(sharingState(false, list), "offline");
  assert.equal(
    sharingState(true, { ...list, reachable: false }),
    "unavailable",
  );
  assert.equal(sharingState(true, list), "available");
});
test("only readable HTTPS share pages can leave Atlas via the iPhone share sheet", () => {
  const url = "https://atlas.example/shared/alice." + "a".repeat(64);
  assert.equal(linkToSend(url), url);
  for (const value of [
    "http://localhost/shared/abc",
    "mailto:person@x.example",
    "https://u:pw@atlas.example/shared/id",
    url + "?token=key",
    url + "#fragment",
    "https://atlas.example/account",
  ]) {
    assert.throws(() => linkToSend(value));
  }
});
