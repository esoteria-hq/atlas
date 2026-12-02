// Help, Send logs to Esoteria: the desktop's log files, as written, go to the user's own Atlas server
// in one gzipped upload, oldest first, and nothing else does; the user hears how it went.
import { mkdirSync, mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { gunzipSync } from "node:zlib";
import { describe, expect, it, vi } from "vitest";
import {
  LOGS_SAID,
  MAX_LOGS_BYTES,
  sendDesktopLogs,
  sendLogsAndSay,
} from "../../src/main/desktop-logs";
import { DESKTOP_VERSION } from "../../src/shared/client-version";

const SERVER = { serverUrl: "https://atlas.example", token: "desktop-key" };

type Post = (url: string, init: RequestInit) => Promise<Response>;

/** Atlas's logs folder: the log and two rotated files, with the crash dumps and a stray file that
 * are not the log beside them. */
function logsFolder(): string {
  const dir = mkdtempSync(join(tmpdir(), "atlas-logs-"));
  writeFileSync(join(dir, "desktop.log"), "newest\n");
  writeFileSync(join(dir, "desktop.1.log"), "older\n");
  writeFileSync(join(dir, "desktop.2.log"), "oldest\n");
  writeFileSync(join(dir, "notes.txt"), "not the log\n");
  mkdirSync(join(dir, "crash-dumps"));
  writeFileSync(join(dir, "crash-dumps", "a.dmp"), "MDMP");
  return dir;
}

const bodyOf = (init: RequestInit | undefined) => {
  const body = init?.body;
  if (!(body instanceof Uint8Array)) throw new Error("no bytes sent");
  return gunzipSync(body).toString("utf8");
};

describe("sending the desktop's logs", () => {
  it("posts the log files, oldest first and gzipped, with this computer's key, and says they went", async () => {
    const post = vi.fn<Post>(async () => new Response(JSON.stringify({ id: "x" })));

    const said = await sendDesktopLogs({ dir: logsFolder(), server: SERVER, post });

    expect(said).toBe(LOGS_SAID.sent);
    expect(post).toHaveBeenCalledTimes(1);
    const [url, init] = post.mock.calls[0] ?? [];
    expect(url).toBe("https://atlas.example/client/logs");
    expect(init?.method).toBe("POST");
    const headers = new Headers(init?.headers);
    expect(headers.get("Authorization")).toBe("Bearer desktop-key");
    expect(headers.get("X-Atlas-Client-Version")).toBe(DESKTOP_VERSION);
    expect(headers.get("Content-Type")).toBe("application/gzip");
    expect(bodyOf(init)).toBe("oldest\nolder\nnewest\n");
  });

  it("sends nothing while signed out, and says so", async () => {
    const post = vi.fn<Post>();

    expect(await sendDesktopLogs({ dir: logsFolder(), server: null, post })).toBe(
      LOGS_SAID.signedOut,
    );
    expect(post).not.toHaveBeenCalled();
  });

  it("says plainly when the server is out of reach, refuses the key, or refuses the upload", async () => {
    const send = (post: Post) => sendDesktopLogs({ dir: logsFolder(), server: SERVER, post });

    expect(
      await send(async () => {
        throw new TypeError("fetch failed");
      }),
    ).toBe(LOGS_SAID.unreachable);
    expect(await send(async () => new Response("", { status: 401 }))).toBe(LOGS_SAID.signedOut);
    expect(await send(async () => new Response("", { status: 413 }))).toBe(LOGS_SAID.tooBig);
    expect(await send(async () => new Response("", { status: 500 }))).toBe(LOGS_SAID.refused);
  });

  it("says there is nothing to send when there is no log yet", async () => {
    const post = vi.fn<Post>();

    const said = await sendDesktopLogs({
      dir: mkdtempSync(join(tmpdir(), "atlas-logs-")),
      server: SERVER,
      post,
    });

    expect(said).toBe(LOGS_SAID.none);
    expect(post).not.toHaveBeenCalled();
  });

  it("sends nothing past what the server takes", async () => {
    const dir = mkdtempSync(join(tmpdir(), "atlas-logs-"));
    // Random bytes don't shrink when gzipped.
    writeFileSync(join(dir, "desktop.log"), crypto.getRandomValues(new Uint8Array(65_536)));
    const post = vi.fn<Post>();

    const said = await sendDesktopLogs({ dir, server: SERVER, post, maxBytes: 1_000 });

    expect(said).toBe(LOGS_SAID.tooBig);
    expect(post).not.toHaveBeenCalled();
    expect(MAX_LOGS_BYTES).toBe(10 * 1024 * 1024);
  });
});

// The user pressed it, so they hear how it went: in the main window's toast while it can show
// one, else in a box of its own (the could-not-start window stands in, or no window is open).
describe("how a send went", () => {
  const quietly = () => vi.spyOn(console, "info").mockImplementation(() => undefined);

  it("is said in the main window when it can show it", async () => {
    quietly();
    const toWindow = vi.fn(() => true);
    const box = vi.fn();

    await sendLogsAndSay({ dir: logsFolder(), server: null, toWindow, box });

    expect(toWindow).toHaveBeenCalledWith(LOGS_SAID.signedOut);
    expect(box).not.toHaveBeenCalled();
  });

  it("is said in a box of its own when there is no main window to say it", async () => {
    quietly();
    const box = vi.fn();

    await sendLogsAndSay({ dir: logsFolder(), server: null, toWindow: () => false, box });

    expect(box).toHaveBeenCalledWith(LOGS_SAID.signedOut);
  });
});
