// This computer's server and token in client.json, and signing out by forgetting the token.
import * as fs from "node:fs";
import { chmodSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it, vi } from "vitest";
import {
  DEFAULT_SERVER_URL,
  forgetToken,
  readConnection,
  saveConnection,
  signInServer,
} from "../../src/main/connection";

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

describe("Atlas Cloud sign-in target and switching", () => {
  it("uses DEFAULT_SERVER_URL when not set up or currently self-hosted, and keeps a hosted server URL", () => {
    const missing = join(mkdtempSync(join(tmpdir(), "atlas-client-")), "client.json");
    expect(signInServer(missing)).toBe(DEFAULT_SERVER_URL);

    const selfHosted = clientFile({
      server_url: "http://127.0.0.1:8700",
      token: "local-secret",
      self_hosted: true,
    });
    expect(signInServer(selfHosted)).toBe(DEFAULT_SERVER_URL);

    const hosted = clientFile({ server_url: "https://cloud.example.com", token: "" });
    expect(signInServer(hosted)).toBe("https://cloud.example.com");
  });

  it("preserves this computer's self-hosted client.json in client-here.json when saving an Atlas Cloud sign-in", () => {
    const dir = mkdtempSync(join(tmpdir(), "atlas-client-"));
    const client = join(dir, "client.json");
    const here = join(dir, "client-here.json");
    writeFileSync(
      client,
      JSON.stringify({
        server_url: "http://127.0.0.1:8700",
        token: "local-secret",
        self_hosted: true,
      }),
    );

    saveConnection("https://atlas.esoteria.ai", "cloud-token", client, here);

    expect(readConnection(client)).toEqual({
      serverUrl: "https://atlas.esoteria.ai",
      token: "cloud-token",
    });
    expect(readConnection(here)).toEqual({
      serverUrl: "http://127.0.0.1:8700",
      token: "local-secret",
      selfHosted: true,
    });
  });

  it("does not cache null in connectionCache when readFileSync fails transiently with unchanged stat", () => {
    const path = clientFile({ server_url: "https://atlas.example/priya", token: "secret" });
    const spy = vi.spyOn(fs, "readFileSync").mockImplementationOnce(() => {
      throw Object.assign(new Error("EBUSY: resource busy or locked"), { code: "EBUSY" });
    });
    try {
      expect(readConnection(path)).toBeNull();
    } finally {
      spy.mockRestore();
    }
    expect(readConnection(path)).toEqual({
      serverUrl: "https://atlas.example/priya",
      token: "secret",
    });
  });

  it.skipIf(process.platform === "win32")(
    "recovers real connection after a permission error clears",
    () => {
      const path = clientFile({ server_url: "https://atlas.example/priya", token: "secret" });
      chmodSync(path, 0o000);
      try {
        expect(readConnection(path)).toBeNull();
      } finally {
        chmodSync(path, 0o600);
      }
      expect(readConnection(path)).toEqual({
        serverUrl: "https://atlas.example/priya",
        token: "secret",
      });
    },
  );
});
