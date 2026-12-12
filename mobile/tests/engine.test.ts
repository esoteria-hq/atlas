import assert from "node:assert/strict";
import { test } from "node:test";
import { createMobileEngine } from "../src/engine.ts";

test("the socket authenticates with subprotocols and preserves a reverse proxy path", async () => {
  const engine = createMobileEngine({
    serverUrl: "https://atlas.example:8443/vivek///",
    token: "my-device-key",
    randomUUID: () => crypto.randomUUID(),
  });
  const screen = await engine.screenSocket("a/b");
  assert.equal(screen?.url, "wss://atlas.example:8443/vivek/screen?ticket=a%2Fb");
  assert.equal(screen?.protocols[0], "atlas-bearer.my-device-key");
  assert.match(screen?.protocols[1] ?? "", /^atlas-client\.\d+\.\d+\.\d+/);
});

test("rejects malformed credentials before opening a socket", () => {
  for (const token of ["", "key,other-protocol", "key with spaces"]) {
    assert.throws(
      () =>
        createMobileEngine({
          serverUrl: "https://atlas.example",
          token,
          randomUUID: () => crypto.randomUUID(),
        }),
      /valid Atlas connection code/,
    );
  }
});
