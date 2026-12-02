// The desktop's crash reports go to the user's own Atlas server and leave this computer once it
// keeps them; one still being written, or one the server didn't take, waits for the next time.
import { mkdirSync, mkdtempSync, readdirSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it, vi } from "vitest";
import {
  forgetCrashReports,
  MAX_CRASH_BYTES,
  sendCrashReports,
} from "../../src/main/crash-reports";
import { DESKTOP_VERSION } from "../../src/shared/client-version";

const SERVER = { serverUrl: "https://atlas.example", token: "desktop-key" };

/** Crashpad's folder with a finished report on a Mac (`pending`, where it stays with uploading
 * off), one on Windows (`reports`) and one it is still writing (`new`). */
function crashFolder(): string {
  const dir = mkdtempSync(join(tmpdir(), "atlas-crashes-"));
  for (const [folder, name] of [
    ["pending", "mac.dmp"],
    ["reports", "windows.dmp"],
    ["new", "writing.dmp"],
  ] as const) {
    mkdirSync(join(dir, folder));
    writeFileSync(join(dir, folder, name), `MDMP ${name}`);
  }
  return dir;
}

const left = (dir: string) =>
  ["pending", "reports", "new"].flatMap((folder) => readdirSync(join(dir, folder)));

describe("sending crash reports", () => {
  it("sends each finished report with this computer's key, and deletes each the server kept", async () => {
    const dir = crashFolder();
    const post = vi.fn<(url: string, init: RequestInit) => Promise<Response>>(
      async () => new Response("{}"),
    );

    await sendCrashReports({ dir, server: SERVER, post });

    expect(post).toHaveBeenCalledTimes(2);
    const [url, init] = post.mock.calls[0] ?? [];
    expect(url).toBe("https://atlas.example/client/crashes");
    expect(init?.method).toBe("POST");
    expect(new Headers(init?.headers).get("Authorization")).toBe("Bearer desktop-key");
    expect(new Headers(init?.headers).get("X-Atlas-Client-Version")).toBe(DESKTOP_VERSION);
    expect(left(dir)).toEqual(["writing.dmp"]);
  });

  it("keeps every report while signed out, or when the server is out of reach or refuses", async () => {
    const dir = crashFolder();
    await sendCrashReports({ dir, server: null, post: vi.fn() });
    await sendCrashReports({
      dir,
      server: SERVER,
      post: async () => {
        throw new TypeError("fetch failed");
      },
    });
    await sendCrashReports({
      dir,
      server: SERVER,
      post: async () => new Response("", { status: 502 }),
    });

    expect(left(dir).sort()).toEqual(["mac.dmp", "windows.dmp", "writing.dmp"]);
  });

  it("deletes a report too big for the server without sending it", async () => {
    const dir = crashFolder();
    writeFileSync(join(dir, "pending", "mac.dmp"), Buffer.alloc(MAX_CRASH_BYTES + 1));
    const post = vi.fn(async () => new Response("{}"));

    await sendCrashReports({ dir, server: SERVER, post });

    expect(post).toHaveBeenCalledOnce();
    expect(left(dir)).toEqual(["writing.dmp"]);
  });
});

// A report kept while signed out or out of reach would go to whoever signs in next: signing out
// deletes every finished one, so none reaches another user's server.
describe("crash reports at sign-out", () => {
  it("are deleted unsent, so the next user's server never gets them", async () => {
    const dir = crashFolder();
    const post = vi.fn(async () => new Response("{}"));

    await forgetCrashReports(dir);
    await sendCrashReports({ dir, server: SERVER, post });

    expect(post).not.toHaveBeenCalled();
    expect(left(dir)).toEqual(["writing.dmp"]);
    await expect(forgetCrashReports(join(dir, "nothing-here"))).resolves.toBeUndefined();
  });
});
