import assert from "node:assert/strict";
import { test } from "node:test";
import { serverAddress } from "../src/server-address.ts";

test("plaintext connections are limited to simulator loopback", () => {
  assert.equal(serverAddress(" http://localhost:8700/ "), "http://localhost:8700");
  assert.equal(serverAddress("http://[::1]:8700"), "http://[::1]:8700");
  assert.equal(serverAddress("http://127.0.0.1:8700/atlas"), "http://127.0.0.1:8700/atlas");
  for (const address of [
    "http://atlas.example",
    "http://127.0.0.1.example",
    "http://localhost@atlas.example",
    "https://user:secret@atlas.example",
    "https://atlas.example?token=secret",
    "https://atlas.example#secret",
    "https://atlas.example\\@other.example",
    "file:///tmp/a",
    "atlas.example",
  ]) {
    assert.throws(() => serverAddress(address), /Atlas address/);
  }
});
