// Where an Esoteria sign-in's key goes: a first launch where Atlas can run on this computer keeps
// it apart until the user chooses where Atlas works, and a self-hosted client.json is never
// overwritten (main/self-hosting/esoteria-sign-in.ts).
import { existsSync, mkdtempSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { readConnection } from "../../src/main/connection";
import {
  readKeptSignIn,
  saveSignIn,
  type SignInFiles,
  chooseCloud,
} from "../../src/main/self-hosting/esoteria-sign-in";

const ESOTERIA = "https://atlas.esoteria.ai";

function profile(client?: object): SignInFiles {
  const home = mkdtempSync(join(tmpdir(), "atlas-sign-in-"));
  const files = { client: join(home, "client.json"), kept: join(home, "esoteria-sign-in.json") };
  if (client) writeFileSync(files.client, JSON.stringify(client));
  return files;
}

const SELF_HOSTED = {
  server_url: "http://127.0.0.1:8700",
  token: "engine-token",
  self_hosted: true,
};

describe("an Esoteria sign-in", () => {
  it("never overwrites a self-hosted client.json: the key is kept apart", () => {
    const files = profile(SELF_HOSTED);
    const before = readFileSync(files.client, "utf8");

    expect(saveSignIn(ESOTERIA, "desktop-key", { runsHere: true, files })).toBe("kept");

    expect(readFileSync(files.client, "utf8")).toBe(before);
    expect(readKeptSignIn(files.kept)).toEqual({ serverUrl: ESOTERIA, token: "desktop-key" });
  });

  it("on a first launch where Atlas can run here, waits apart for the user's choice", () => {
    const files = profile();

    expect(saveSignIn(ESOTERIA, "desktop-key", { runsHere: true, files })).toBe("kept");

    expect(existsSync(files.client)).toBe(false);
    expect(readKeptSignIn(files.kept)?.token).toBe("desktop-key");
  });

  it("on a computer that can't run Atlas, connects it to Esoteria at once, as before", () => {
    const files = profile();

    expect(saveSignIn(ESOTERIA, "desktop-key", { runsHere: false, files })).toBe("client");

    expect(readConnection(files.client)).toEqual({ serverUrl: ESOTERIA, token: "desktop-key" });
    expect(existsSync(files.kept)).toBe(false);
  });

  it("signing in again to Esoteria's server replaces its key in client.json", () => {
    const files = profile({ server_url: ESOTERIA });

    expect(saveSignIn(ESOTERIA, "new-key", { runsHere: true, files })).toBe("client");

    expect(readConnection(files.client)).toEqual({ serverUrl: ESOTERIA, token: "new-key" });
  });

  it("is kept readable by this user alone", () => {
    const files = profile();
    saveSignIn(ESOTERIA, "desktop-key", { runsHere: true, files });

    expect(statSync(files.kept).mode.toString(8).slice(-3)).toBe("600");
  });
});

describe("choosing Esoteria's cloud", () => {
  it("connects this computer with the kept sign-in", () => {
    const files = profile();
    saveSignIn(ESOTERIA, "desktop-key", { runsHere: true, files });

    chooseCloud(files);

    expect(readConnection(files.client)).toEqual({ serverUrl: ESOTERIA, token: "desktop-key" });
  });

  it("refuses with no sign-in kept, and over a self-hosted client.json", () => {
    expect(() => chooseCloud(profile())).toThrow(/No Esoteria sign-in/);

    const files = profile(SELF_HOSTED);
    saveSignIn(ESOTERIA, "desktop-key", { runsHere: true, files });
    expect(() => chooseCloud(files)).toThrow(/runs Atlas itself/);
    expect(readConnection(files.client)?.selfHosted).toBe(true);
  });
});
