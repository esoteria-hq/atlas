// This computer's server and token in client.json, and signing out by forgetting the token.
import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { forgetToken, readConnection } from "../../src/main/connection";

const clientFile = (contents: object) => {
  const path = join(mkdtempSync(join(tmpdir(), "atlas-client-")), "client.json");
  writeFileSync(path, JSON.stringify(contents));
  return path;
};

describe("signing this computer out", () => {
  it("forgets the token and keeps the server, so the window opens on Signed out", () => {
    const path = clientFile({ server_url: "https://atlas.example/priya", token: "secret" });
    forgetToken(path);
    expect(readConnection(path)).toEqual({ serverUrl: "https://atlas.example/priya", token: "" });
    expect(readFileSync(path, "utf8")).not.toContain("secret");
  });

  it("leaves a computer that isn't set up as it is", () => {
    const path = join(mkdtempSync(join(tmpdir(), "atlas-client-")), "client.json");
    expect(() => forgetToken(path)).not.toThrow();
    expect(readConnection(path)).toBeNull();
  });
});

describe("a self-hosted Atlas's client.json", () => {
  it("says the server is the user's own engine, which signing out keeps", () => {
    const path = clientFile({
      server_url: "http://127.0.0.1:8700",
      token: "secret",
      self_hosted: true,
    });
    expect(readConnection(path)).toEqual({
      serverUrl: "http://127.0.0.1:8700",
      token: "secret",
      selfHosted: true,
    });
    forgetToken(path);
    expect(readConnection(path)?.selfHosted).toBe(true);
  });

  it("reads as Esoteria's server when the mark is missing or isn't true", () => {
    for (const mark of [{}, { self_hosted: "yes" }, { self_hosted: false }]) {
      const path = clientFile({ server_url: "https://atlas.example", token: "t", ...mark });
      expect(readConnection(path)).toEqual({ serverUrl: "https://atlas.example", token: "t" });
    }
  });
});

describe("a client.json an older or broken app left", () => {
  it.each([
    ["not JSON", "{ not json"],
    ["null", "null"],
    ["a list", '["https://atlas.example/priya"]'],
  ])("reads as not set up, and signing out leaves it as it is: %s", (_, contents) => {
    const path = join(mkdtempSync(join(tmpdir(), "atlas-client-")), "client.json");
    writeFileSync(path, contents);
    expect(readConnection(path)).toBeNull();
    expect(() => forgetToken(path)).not.toThrow();
    expect(readFileSync(path, "utf8")).toBe(contents);
  });

  it("a server that is not text is not set up", () => {
    expect(readConnection(clientFile({ server_url: 7, token: "secret" }))).toBeNull();
  });

  it("a token that is not text is no token", () => {
    const path = clientFile({ server_url: "https://atlas.example/priya", token: 42 });
    expect(readConnection(path)).toEqual({ serverUrl: "https://atlas.example/priya", token: "" });
  });
});
