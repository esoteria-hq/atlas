import { test } from "node:test";
import assert from "node:assert/strict";
import { recordingName } from "../src/day/recording-file";
test("sign out only removes pending audio produced by the recorder", () => {
  const name = "recording-A024FA29-A846-4248-91FE-5B8825B25701.m4a";
  const base = "file:///tmp/Library/Caches/";
  const saved = (path: string) => JSON.stringify({ uri: path });
  assert.equal(recordingName(saved(base + "ExpoAudio/" + name), base), name);
  for (const uri of [
    base + "ExpoAudio/../" + name,
    base + name,
    "file:///private/ExpoAudio/" + name,
    base + "ExpoAudio/logins.csv",
    base + "ExpoAudio/" + name + "?a",
  ])
    assert.equal(recordingName(saved(uri), base), null);
  assert.equal(recordingName("{}", base), null);
  assert.equal(recordingName("bad", base), null);
});
