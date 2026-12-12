// Where Atlas runs, as main switches it: a connect code is checked against the Atlas it names
// before client.json changes, this computer's own client.json is set aside and put back, and a
// code that is wrong or out of reach changes nothing.
import {
  chmodSync,
  existsSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  statSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { DESKTOP_VERSION } from "../../src/shared/client-version";
import { whereAtlasRuns } from "../../src/main/where-atlas-runs";
import { phonePairing } from "../../src/main/phone-pairing";

const MAC_MINI_CODE =
  "atlas1_eyJzZXJ2ZXJfdXJsIjoiaHR0cDovLzEwMC42NC4wLjk6ODcwMCIsInRva2VuIjoidG9rLTEyMyJ9";
const THIS_COMPUTER = { server_url: "http://127.0.0.1:8700", token: "mine", self_hosted: true };

type Answer = { status: number; body?: unknown } | "down";

function world({
  client,
  clientHere,
  engines = {},
}: {
  client?: object;
  clientHere?: object;
  engines?: Record<string, { token: string; computer?: string; min?: string; health?: Answer }>;
} = {}) {
  const home = mkdtempSync(join(tmpdir(), "atlas-where-"));
  const clientFile = join(home, "client.json");
  const clientHereFile = join(home, "client-here.json");
  if (client) writeFileSync(clientFile, JSON.stringify(client), { mode: 0o600 });
  if (clientHere) writeFileSync(clientHereFile, JSON.stringify(clientHere), { mode: 0o600 });
  const asked: string[] = [];
  const fetch = (url: string, init: RequestInit): Promise<Response> => {
    asked.push(url);
    const { origin, pathname } = new URL(url);
    const engine = engines[origin];
    if (!engine) return Promise.reject(new TypeError("fetch failed"));
    const token = new Headers(init.headers).get("authorization");
    const answer: Answer =
      token !== `Bearer ${engine.token}`
        ? { status: 401 }
        : pathname === "/health"
          ? (engine.health ?? {
              status: 200,
              body: { ok: true, version: "0.1.12", computer: engine.computer ?? null },
            })
          : { status: 200, body: { min_version: engine.min ?? "0.0.0", version: "0.1.12" } };
    if (answer === "down") return Promise.reject(new TypeError("fetch failed"));
    return Promise.resolve(
      new Response(JSON.stringify(answer.body ?? {}), { status: answer.status }),
    );
  };
  const runs = whereAtlasRuns({ clientFile, clientHereFile, fetch });
  const read = (path: string): unknown =>
    existsSync(path) ? JSON.parse(readFileSync(path, "utf8")) : null;
  return {
    runs,
    asked,
    clientFile,
    client: () => read(clientFile),
    clientHere: () => read(clientHereFile),
    clientMode: () => statSync(clientFile).mode & 0o777,
    clientHereMode: () => statSync(clientHereFile).mode & 0o777,
    /** Leaves a client file readable by others, as one written by hand or an older Atlas may be. */
    loosen: (path: "client" | "here") =>
      chmodSync(path === "client" ? clientFile : clientHereFile, 0o644),
  };
}

const MAC_MINI = { "http://100.64.0.9:8700": { token: "tok-123", computer: "Mac mini" } };

describe("connecting to Atlas on another computer", () => {
  it("checks the code reaches a working Atlas, then points the app at it and sets this computer's Atlas aside", async () => {
    const at = world({ client: THIS_COMPUTER, engines: MAC_MINI });

    const connected = await at.runs.connect(`  ${MAC_MINI_CODE}\n`);

    expect(connected).toEqual({ ok: true });
    expect(at.client()).toEqual({
      server_url: "http://100.64.0.9:8700",
      token: "tok-123",
      self_hosted: true,
    });
    // Windows has no file modes: the user's profile folder's ACL keeps it theirs.
    if (process.platform !== "win32") expect(at.clientMode()).toBe(0o600);
    expect(at.clientHere()).toEqual(THIS_COMPUTER);
  });

  // Windows has no file modes: the user's profile folder's ACL keeps it theirs.
  it.skipIf(process.platform === "win32")(
    "sets this computer's client.json aside readable by the user alone, whatever its mode was",
    async () => {
      const at = world({ client: THIS_COMPUTER, engines: MAC_MINI });
      at.loosen("client");

      expect(await at.runs.connect(MAC_MINI_CODE)).toEqual({ ok: true });

      expect(at.clientHere()).toEqual(THIS_COMPUTER);
      expect(at.clientHereMode()).toBe(0o600);
    },
  );

  it("sets aside an engine at this computer's address that isn't marked self-hosted too", async () => {
    const here = { server_url: "http://127.0.0.1:41000", token: "dev" };
    const at = world({ client: here, engines: MAC_MINI });

    expect(await at.runs.connect(MAC_MINI_CODE)).toEqual({ ok: true });

    expect(at.clientHere()).toEqual(here);
    expect(at.runs.switchToThisComputer()).toBe("switched");
    expect(at.client()).toEqual(here);
  });

  it("from Welcome, where nothing was set up here, writes the app's client.json alone", async () => {
    const at = world({ engines: MAC_MINI });

    expect(await at.runs.connect(MAC_MINI_CODE)).toEqual({ ok: true });

    expect(at.client()).toMatchObject({ server_url: "http://100.64.0.9:8700" });
    expect(at.clientHere()).toBeNull();
  });

  it("leaves this computer's client.json in place when the new one can't be written", async () => {
    const at = world({ client: THIS_COMPUTER, engines: MAC_MINI });
    mkdirSync(`${at.clientFile}.next`);

    await expect(at.runs.connect(MAC_MINI_CODE)).rejects.toThrow();

    expect(at.client()).toEqual(THIS_COMPUTER);
    expect(at.clientHere()).toBeNull();
  });

  it("from one other computer to another keeps this computer's Atlas set aside as it was", async () => {
    const at = world({
      client: { server_url: "http://192.168.1.7:8700", token: "old", self_hosted: true },
      clientHere: THIS_COMPUTER,
      engines: MAC_MINI,
    });

    expect(await at.runs.connect(MAC_MINI_CODE)).toEqual({ ok: true });

    expect(at.clientHere()).toEqual(THIS_COMPUTER);
  });

  it.each([
    ["words that aren't a code", "please connect me", "not-a-code"],
    ["a code of a later version", MAC_MINI_CODE.replace("atlas1_", "atlas2_"), "not-a-code"],
    ["a code cut short", MAC_MINI_CODE.slice(0, 40), "not-a-code"],
  ])("refuses %s and changes nothing", async (_, code, why) => {
    const at = world({ client: THIS_COMPUTER, engines: MAC_MINI });

    expect(await at.runs.connect(code)).toEqual({ ok: false, why, address: null });

    expect(at.client()).toEqual(THIS_COMPUTER);
    expect(at.clientHere()).toBeNull();
    expect(at.asked).toEqual([]);
  });

  it.each([
    ["no engine answers there", {}, "unreachable"],
    [
      "the engine there takes another key",
      { "http://100.64.0.9:8700": { token: "newer" } },
      "refused",
    ],
    [
      "something that isn't Atlas answers",
      { "http://100.64.0.9:8700": { token: "tok-123", health: { status: 200, body: "<html>" } } },
      "not-atlas",
    ],
    [
      "that Atlas needs a newer app",
      { "http://100.64.0.9:8700": { token: "tok-123", min: "999.0.0" } },
      "app-too-old",
    ],
  ])("says why when %s, and changes nothing", async (_, engines, why) => {
    const at = world({ client: THIS_COMPUTER, engines });

    expect(await at.runs.connect(MAC_MINI_CODE)).toEqual({
      ok: false,
      why,
      address: "http://100.64.0.9:8700",
    });

    expect(at.client()).toEqual(THIS_COMPUTER);
    expect(at.clientHere()).toBeNull();
  });

  it("takes an app as new as the engine's floor", async () => {
    const at = world({
      engines: { "http://100.64.0.9:8700": { token: "tok-123", min: DESKTOP_VERSION } },
    });

    expect(await at.runs.connect(MAC_MINI_CODE)).toEqual({ ok: true });
  });
});

describe("using this computer's Atlas again", () => {
  it("puts this computer's own client.json back", async () => {
    const at = world({
      client: { server_url: "http://100.64.0.9:8700", token: "tok-123", self_hosted: true },
      clientHere: THIS_COMPUTER,
    });

    expect(at.runs.switchToThisComputer()).toBe("switched");

    expect(at.client()).toEqual(THIS_COMPUTER);
    expect(at.clientHere()).toBeNull();
  });

  it.skipIf(process.platform === "win32")(
    "puts it back readable by the user alone, whatever mode it was set aside with",
    () => {
      const at = world({
        client: { server_url: "http://100.64.0.9:8700", token: "tok-123", self_hosted: true },
        clientHere: THIS_COMPUTER,
      });
      at.loosen("here");

      expect(at.runs.switchToThisComputer()).toBe("switched");

      expect(at.client()).toEqual(THIS_COMPUTER);
      expect(at.clientMode()).toBe(0o600);
    },
  );

  it("says none is here when Atlas was never set up on this computer, and changes nothing", () => {
    const elsewhere = { server_url: "http://100.64.0.9:8700", token: "tok-123", self_hosted: true };
    const at = world({ client: elsewhere });

    expect(at.runs.switchToThisComputer()).toBe("none-here");

    expect(at.client()).toEqual(elsewhere);
  });
});

describe("where Atlas runs now", () => {
  it("is this computer when the app reaches it at this computer's own address", async () => {
    const at = world({ client: THIS_COMPUTER });

    expect(await at.runs.place()).toEqual({
      on: "this-computer",
      address: "http://127.0.0.1:8700",
    });
  });

  it("is another computer, named as its engine names it, with whether Atlas is set up here too", async () => {
    const at = world({
      client: { server_url: "http://100.64.0.9:8700", token: "tok-123", self_hosted: true },
      clientHere: THIS_COMPUTER,
      engines: MAC_MINI,
    });

    expect(await at.runs.place()).toEqual({
      on: "another-computer",
      address: "http://100.64.0.9:8700",
      computer: "Mac mini",
      thisComputerToo: true,
    });
  });

  it("is another computer with no name while its engine doesn't answer", async () => {
    const at = world({
      client: { server_url: "http://100.64.0.9:8700", token: "tok-123", self_hosted: true },
    });

    expect(await at.runs.place()).toEqual({
      on: "another-computer",
      address: "http://100.64.0.9:8700",
      computer: null,
      thisComputerToo: false,
    });
  });

  it("is this computer for an engine at this computer's address that isn't marked self-hosted", async () => {
    const at = world({ client: { server_url: "http://127.0.0.1:41000", token: "dev" } });

    expect(await at.runs.place()).toEqual({
      on: "this-computer",
      address: "http://127.0.0.1:41000",
    });
  });

  it("is Esoteria's server for a computer signed in with Esoteria, and nowhere before any", async () => {
    expect(
      await world({ client: { server_url: "https://atlas.esoteria.ai", token: "k" } }).runs.place(),
    ).toEqual({ on: "esoteria", address: "https://atlas.esoteria.ai" });
    expect(await world().runs.place()).toEqual({ on: "nowhere" });
  });

  it("saves multiple remote computers with 0600 permissions, switches between them, and removes one", async () => {
    const LINUX_BOX_CODE =
      "atlas1_" +
      Buffer.from(
        JSON.stringify({ server_url: "http://100.64.0.22:8700", token: "tok-linux" }),
      ).toString("base64url");
    const at = world({
      client: THIS_COMPUTER,
      engines: {
        ...MAC_MINI,
        "http://100.64.0.22:8700": { token: "tok-linux", computer: "Linux box" },
      },
    });

    expect(await at.runs.connect(MAC_MINI_CODE)).toEqual({ ok: true });
    expect(await at.runs.connect(LINUX_BOX_CODE)).toEqual({ ok: true });

    const saved = at.runs.saved();
    expect(saved).toEqual([
      { serverUrl: "http://100.64.0.22:8700", computer: "Linux box", active: true },
      { serverUrl: "http://100.64.0.9:8700", computer: "Mac mini", active: false },
    ]);
    // Saved list never leaks tokens.
    expect(JSON.stringify(saved)).not.toContain("tok-123");
    expect(JSON.stringify(saved)).not.toContain("tok-linux");

    expect(await at.runs.switchTo("http://100.64.0.9:8700")).toEqual({ ok: true });
    expect(at.client()).toEqual({
      server_url: "http://100.64.0.9:8700",
      token: "tok-123",
      self_hosted: true,
    });

    at.runs.removeSaved("http://100.64.0.22:8700");
    expect(at.runs.saved()).toEqual([
      { serverUrl: "http://100.64.0.9:8700", computer: "Mac mini", active: true },
    ]);
  });
});

describe("connecting a phone", () => {
  it("only sends the desktop key to our Atlas, even when the phone reaches it at another address", async () => {
    const { clientFile } = world({ client: THIS_COMPUTER });
    const requested: string[] = [];
    const phone = phonePairing({
      clientFile,
      fetch: async (url, init) => {
        requested.push(url);
        expect(new Headers(init.headers).get("authorization")).toBe("Bearer mine");
        expect(init.redirect).toBe("error");
        expect(init.method).toBe("POST");
        expect(init.body).toBe(JSON.stringify({ server_url: "https://mini.example/atlas" }));
        return Response.json({ code: "atlas_pair1_abc", expires_in: 300, token: "secret" });
      },
    });
    const before = Date.now();
    const result = await phone.issue(" https://mini.example/atlas/ ");
    expect(requested).toEqual(["http://127.0.0.1:8700/pairing/tickets"]);
    expect(result).toEqual({ code: "atlas_pair1_abc", expiresAt: expect.any(Number) });
    expect(result.expiresAt).toBeGreaterThanOrEqual(before + 300_000);
    expect(result.expiresAt).toBeLessThanOrEqual(Date.now() + 300_000);
  });

  it("keeps an existing code valid when the address is unusable on the phone", async () => {
    const { clientFile } = world({ client: THIS_COMPUTER });
    const requested: string[] = [];
    const phone = phonePairing({
      clientFile,
      fetch: async (url) => {
        requested.push(url);
        return new Response(null, { status: 400 });
      },
    });
    for (const address of [
      "https://127.1:8700",
      "https://localhost.",
      "https://test.localhost",
      "https://[::1]",
      "https://[::ffff:127.0.0.1]",
      "https://0.0.0.0",
      "https://[::]",
      "http://mini.local:8700",
      "https://host:0",
      "https://someone@mini.example",
      "https://mini.example/?token=key",
      "https://mini.example/#key",
      "https://example.com/my address",
      "atlas1_nope",
    ]) {
      await expect(phone.issue(address)).rejects.toThrow();
    }
    expect(requested).toEqual([]);
  });

  it("only exposes device details to the owner, and restricts revocation to one device ID", async () => {
    const { clientFile } = world({ client: THIS_COMPUTER });
    const requested: string[] = [];
    let owner = false;
    const phone = phonePairing({
      clientFile,
      fetch: async (url, init) => {
        requested.push(init.method + " " + url);
        expect(new Headers(init.headers).get("authorization")).toBe("Bearer mine");
        return init.method === "DELETE"
          ? new Response(null, { status: 204 })
          : Response.json({
              devices: [{ id: "abcdef012345", name: "iPhone", created_at: "", token: "secret" }],
              can_manage: owner,
            });
      },
    });
    expect(await phone.list()).toEqual({ canManage: false });
    owner = true;
    expect(await phone.list()).toEqual({
      canManage: true,
      devices: [{ id: "abcdef012345", name: "iPhone", createdAt: "" }],
    });
    await expect(phone.revoke("../other")).rejects.toThrow();
    await phone.revoke("abcdef012345");
    expect(requested).toEqual([
      "GET http://127.0.0.1:8700/pairing/devices",
      "GET http://127.0.0.1:8700/pairing/devices",
      "DELETE http://127.0.0.1:8700/pairing/devices/abcdef012345",
    ]);
  });

  it("never tries self-hosted device management with a Cloud credential", async () => {
    const { clientFile } = world({
      client: { server_url: "https://atlas.esoteria.ai", token: "cloud" },
    });
    const requested: string[] = [];
    const phone = phonePairing({
      clientFile,
      fetch: async (url) => {
        requested.push(url);
        return new Response(null, { status: 404 });
      },
    });
    await expect(phone.list()).rejects.toThrow();
    await expect(phone.issue("https://mini.example")).rejects.toThrow();
    await expect(phone.revoke("abcdef012345")).rejects.toThrow();
    expect(requested).toEqual([]);
  });
});
