// The device line: main dials WS /device with the token and keeps the line alive.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { version } from "../../package.json";
import {
  CLIENT_VERSION_SUBPROTOCOL,
  type DeviceAsk,
  type DeviceResult,
  type FilesFolder,
} from "../../src/contract/generated";
import { DeviceRefused } from "../../src/main/device/asks";
import {
  ANSWER_MS,
  type LinePorts,
  type LineSocket,
  openDeviceLine,
  QUIET_MS,
} from "../../src/main/device/line";
import { FIRST_WAIT_MS, LONGEST_WAIT_MS, redialWait } from "../../src/shared/redial";

const SERVER = { serverUrl: "https://dana.atlas.example.com", token: "rep-token" };

class FakeSocket implements LineSocket {
  sent: unknown[] = [];
  closed = false;
  constructor(
    readonly url: string,
    readonly protocols: string[],
    private readonly events: { open(): void; message(text: string): void; closed(): void },
  ) {}
  send(text: string) {
    this.sent.push(JSON.parse(text));
  }
  close() {
    this.closed = true;
  }
  opens() {
    this.events.open();
  }
  says(frame: unknown) {
    this.events.message(JSON.stringify(frame));
  }
  saysText(text: string) {
    this.events.message(text);
  }
  drops() {
    this.events.closed();
  }
}

function line(
  answer: (ask: DeviceAsk, signal?: AbortSignal) => Promise<DeviceResult> = async () => ({
    notes: [],
    more: false,
  }),
  { timezone, random = () => 0 }: { timezone?: string; random?: () => number } = {},
) {
  const sockets: FakeSocket[] = [];
  let connectors: ("apple_notes" | "imessage" | "mac_files")[] = ["apple_notes"];
  let filesOpen: FilesFolder[] | undefined;
  const ports: LinePorts = {
    connection: () => SERVER,
    open: (url, protocols, events) => {
      const socket = new FakeSocket(url, protocols, events);
      sockets.push(socket);
      return socket;
    },
    hello: () => ({
      device_id: "mac-1",
      name: "Rowan's MacBook Pro",
      platform: "macos",
      connectors,
      ...(timezone ? { timezone } : {}),
      ...(filesOpen ? { files_open: filesOpen } : {}),
    }),
    answer,
    random,
  };
  const opened = openDeviceLine(ports);
  return {
    opened,
    sockets,
    latest: () => {
      const socket = sockets[sockets.length - 1];
      if (!socket) throw new Error("the line never dialled");
      return socket;
    },
    switchTo: (now: typeof connectors) => {
      connectors = now;
      opened.switched();
    },
    foldersOpen: (now: FilesFolder[]) => {
      filesOpen = now;
    },
  };
}

const ask: DeviceAsk = {
  type: "ask",
  id: "1",
  method: "notes.search",
  params: { query: "Acme", limit: 20 },
};

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

describe("the device line", () => {
  it("dials /device with the token and says hello with what is switched on here", () => {
    const { latest } = line();
    latest().opens();

    expect(latest().url).toBe("wss://dana.atlas.example.com/device");
    expect(latest().protocols).toEqual([
      "atlas-bearer.rep-token",
      `${CLIENT_VERSION_SUBPROTOCOL}${version}`,
    ]);
    expect(latest().sent).toEqual([
      {
        type: "hello",
        device_id: "mac-1",
        name: "Rowan's MacBook Pro",
        platform: "macos",
        connectors: ["apple_notes"],
      },
    ]);
  });

  it("answers an ask with what was found", async () => {
    const found = { notes: [], more: false };
    const answer = vi.fn(async () => found);
    const { latest } = line(answer);
    latest().opens();
    latest().says({ type: "ready" });

    latest().says(ask);
    await vi.waitFor(() => expect(latest().sent).toHaveLength(2));

    expect(answer).toHaveBeenCalledWith(ask, expect.any(AbortSignal));
    expect(latest().sent[1]).toEqual({ type: "answer", id: "1", result: found });
  });

  it("refuses an ask with the refusal's code and words, and anything else as failed", async () => {
    const answer = vi
      .fn<(ask: DeviceAsk) => Promise<DeviceResult>>()
      .mockRejectedValueOnce(new DeviceRefused("switched_off", "Apple Notes is switched off."))
      .mockRejectedValueOnce(new Error("osascript exploded"));
    const { latest } = line(answer);
    latest().opens();

    latest().says(ask);
    latest().says({ ...ask, id: "2" });
    await vi.waitFor(() => expect(latest().sent).toHaveLength(3));

    expect(latest().sent.slice(1)).toEqual([
      {
        type: "refusal",
        id: "1",
        code: "switched_off",
        message: "Apple Notes is switched off.",
      },
      {
        type: "refusal",
        id: "2",
        code: "failed",
        message: "Something went wrong on this computer: osascript exploded",
      },
    ]);
  });

  it("says a press may have landed only to an engine that asks to be told", async () => {
    const answer = async () => {
      throw new DeviceRefused("unconfirmed", "It may have been done.");
    };
    const { latest } = line(answer);
    latest().opens();

    const click = { type: "ask", method: "apps.click" };
    latest().says({ ...click, id: "1", params: { pid: 412 } });
    latest().says({ ...click, id: "2", params: { pid: 412, tell_unconfirmed: null } });
    latest().says({ ...click, id: "3", params: { pid: 412, tell_unconfirmed: true } });
    await vi.waitFor(() => expect(latest().sent).toHaveLength(4));

    expect(latest().sent.slice(1)).toMatchObject([
      { id: "1", code: "failed", message: "It may have been done." },
      { id: "2", code: "failed" },
      { id: "3", code: "unconfirmed" },
    ]);
  });

  it("refuses an ask for a method this app doesn't know, without doing anything", async () => {
    const answer = vi.fn(async () => ({ notes: [], more: false }));
    const { latest } = line(answer);
    latest().opens();

    latest().says({ ...ask, method: "fax.send" });
    await vi.waitFor(() => expect(latest().sent).toHaveLength(2));

    expect(answer).not.toHaveBeenCalled();
    expect(latest().sent[1]).toEqual({
      type: "refusal",
      id: "1",
      code: "bad_request",
      message: "This computer can't do fax.send.",
    });
  });

  it("leaves a frame it can't read unanswered", async () => {
    const answer = vi.fn(async () => ({ notes: [], more: false }));
    const { latest } = line(answer);
    latest().opens();

    expect(() => latest().saysText("{ not json")).not.toThrow();
    latest().says({ type: "later" });
    latest().says({ ...ask, id: 7 });
    latest().says({ ...ask, params: "notes" });
    latest().says(ask);
    await vi.waitFor(() => expect(latest().sent).toHaveLength(2));

    expect(answer).toHaveBeenCalledTimes(1);
  });

  it("sends the switches when the rep changes them, and that the rep is here", () => {
    const { latest, switchTo, opened } = line();
    latest().opens();

    switchTo(["apple_notes", "imessage"]);
    opened.active();

    expect(latest().sent.slice(1)).toEqual([
      { type: "connectors", connectors: ["apple_notes", "imessage"] },
      { type: "active" },
    ]);
  });

  it("tells the engine which of Files' folders it may open, and nothing when nothing changed", () => {
    const { latest, switchTo, foldersOpen, opened } = line();
    foldersOpen([]);
    latest().opens();

    switchTo(["mac_files"]);
    opened.switched();
    foldersOpen(["documents"]);
    opened.switched();
    opened.switched();

    expect(latest().sent).toEqual([
      expect.objectContaining({ type: "hello", files_open: [] }),
      { type: "connectors", connectors: ["mac_files"], files_open: [] },
      { type: "connectors", connectors: ["mac_files"], files_open: ["documents"] },
    ]);
  });

  it("tells a new line's engine everything again, in its hello", () => {
    const { latest, foldersOpen, opened, sockets } = line();
    foldersOpen(["documents"]);
    latest().opens();
    latest().drops();
    vi.advanceTimersByTime(FIRST_WAIT_MS);
    latest().opens();
    opened.switched();

    expect(sockets).toHaveLength(2);
    expect(latest().sent).toEqual([
      expect.objectContaining({ type: "hello", files_open: ["documents"] }),
    ]);
  });

  it("says the zone this computer's clock is in, and tells the engine when it moves", () => {
    const { latest, opened } = line();
    latest().opens();

    opened.zoned("Europe/London");

    expect(latest().sent.slice(1)).toEqual([{ type: "timezone", timezone: "Europe/London" }]);
  });

  it("tells the engine when the user switches the Mac route on or off here", () => {
    const { latest, opened } = line();
    latest().opens();

    opened.routed(true);
    opened.routed(false);

    expect(latest().sent.slice(1)).toEqual([
      { type: "mac_route", on: true },
      { type: "mac_route", on: false },
    ]);
  });

  it("redials after a drop on the chat socket's rule: 1 s, twice as long each time, to 60 s, from 1 s again once ready", () => {
    const { sockets, latest } = line();
    const waits = [1_000, 2_000, 4_000, 8_000, 16_000, 32_000, 60_000, 60_000];

    for (const [dialled, wait] of waits.entries()) {
      latest().drops();
      vi.advanceTimersByTime(wait - 1);
      expect(sockets).toHaveLength(dialled + 1);
      vi.advanceTimersByTime(1);
      expect(sockets).toHaveLength(dialled + 2);
    }

    latest().opens();
    latest().says({ type: "ready" });
    latest().drops();
    vi.advanceTimersByTime(1_000);
    expect(sockets).toHaveLength(waits.length + 2);
  });

  it("keeps backoff after a failed wake redial instead of resetting to 1 s", () => {
    const { sockets, latest, opened } = line();
    for (let drop = 0; drop < 5; drop += 1) {
      latest().drops();
      vi.advanceTimersByTime(LONGEST_WAIT_MS);
    }
    latest().drops();
    const before = sockets.length;

    opened.check();
    vi.advanceTimersByTime(0);
    expect(sockets).toHaveLength(before + 1);

    latest().drops();
    vi.advanceTimersByTime(FIRST_WAIT_MS);
    expect(sockets).toHaveLength(before + 1);
  });

  it("backs off consecutive short-lived ready-then-drop flaps instead of redialling every second", () => {
    const { sockets, latest } = line();
    latest().opens();
    latest().says({ type: "ready" });
    latest().drops();
    vi.advanceTimersByTime(FIRST_WAIT_MS);
    expect(sockets).toHaveLength(2);

    latest().opens();
    latest().says({ type: "ready" });
    latest().drops();
    vi.advanceTimersByTime(FIRST_WAIT_MS);
    expect(sockets).toHaveLength(2);
    vi.advanceTimersByTime(FIRST_WAIT_MS);
    expect(sockets).toHaveLength(3);

    latest().opens();
    latest().says({ type: "ready" });
    vi.advanceTimersByTime(QUIET_MS);
    latest().says({ type: "ready" });
    latest().drops();
    vi.advanceTimersByTime(FIRST_WAIT_MS);
    expect(sockets).toHaveLength(4);
  });

  it("spreads its redials, so lines dropped together don't all come back at once", () => {
    const { sockets, latest } = line(undefined, { random: () => 0.9 });
    latest().drops();
    vi.advanceTimersByTime(redialWait("failed", 1, () => 0.9, { spread: true }) - 1);
    expect(sockets).toHaveLength(1);
    vi.advanceTimersByTime(1);
    expect(sockets).toHaveLength(2);
  });

  it("checks a quiet line is alive, and redials one the engine stopped answering", () => {
    const { sockets, latest } = line(undefined, { timezone: "Asia/Kolkata" });
    latest().opens();
    latest().says({ type: "ready" });

    vi.advanceTimersByTime(QUIET_MS);
    expect(latest().sent.at(-1)).toEqual({ type: "timezone", timezone: "Asia/Kolkata" });
    latest().says({ type: "ready" });
    vi.advanceTimersByTime(ANSWER_MS);
    expect(sockets).toHaveLength(1);

    vi.advanceTimersByTime(QUIET_MS - ANSWER_MS);
    expect(latest().sent).toHaveLength(3);
    vi.advanceTimersByTime(ANSWER_MS - 1);
    expect(latest().closed).toBe(false);
    vi.advanceTimersByTime(1);
    expect(latest().closed).toBe(true);
    vi.advanceTimersByTime(FIRST_WAIT_MS);
    expect(sockets).toHaveLength(2);
  });

  it("redials a line that never opens or is never made ready", () => {
    const { sockets, latest } = line();
    vi.advanceTimersByTime(ANSWER_MS);
    expect(latest().closed).toBe(true);
    vi.advanceTimersByTime(FIRST_WAIT_MS);
    expect(sockets).toHaveLength(2);

    latest().opens();
    vi.advanceTimersByTime(ANSWER_MS);
    expect(sockets[1]?.closed).toBe(true);
  });

  it("never drops a quiet line it has no way to check", () => {
    const { sockets, latest } = line();
    latest().opens();
    latest().says({ type: "ready" });
    vi.advanceTimersByTime(10 * QUIET_MS);
    expect(latest().closed).toBe(false);
    expect(sockets).toHaveLength(1);
  });

  it("on a wake, dials within 250 ms if the line is down, and checks it if it looks open", () => {
    const { sockets, latest, opened } = line(undefined, {
      timezone: "Asia/Kolkata",
      random: () => 0.9,
    });
    for (let drop = 0; drop < 8; drop += 1) {
      latest().drops();
      vi.advanceTimersByTime(LONGEST_WAIT_MS);
    }
    latest().drops();
    const dials = sockets.length;
    opened.check();
    vi.advanceTimersByTime(redialWait("network-returned", 0, () => 0.9) - 1);
    expect(sockets).toHaveLength(dials);
    vi.advanceTimersByTime(1);
    expect(sockets).toHaveLength(dials + 1);

    latest().opens();
    latest().says({ type: "ready" });
    opened.check();
    expect(latest().sent.at(-1)).toEqual({ type: "timezone", timezone: "Asia/Kolkata" });
    vi.advanceTimersByTime(ANSWER_MS);
    expect(latest().closed).toBe(true);
    vi.advanceTimersByTime(FIRST_WAIT_MS);
    expect(sockets).toHaveLength(dials + 2);
  });

  it("closes the line as the computer goes to sleep, dials nothing while asleep, and dials within 250 ms on the wake", () => {
    const { sockets, latest, opened } = line(undefined, { random: () => 0.9 });
    latest().opens();
    latest().says({ type: "ready" });

    opened.sleep();
    expect(latest().closed).toBe(true);
    latest().drops();
    vi.advanceTimersByTime(LONGEST_WAIT_MS);
    expect(sockets).toHaveLength(1);

    opened.check();
    vi.advanceTimersByTime(redialWait("network-returned", 0, () => 0.9));
    expect(sockets).toHaveLength(2);
  });

  it("dials nothing while asleep, even with a redial already waiting", () => {
    const { sockets, latest, opened } = line();
    latest().drops();

    opened.sleep();
    vi.advanceTimersByTime(LONGEST_WAIT_MS);

    expect(sockets).toHaveLength(1);
  });

  it("keeps a line that answers the check on a wake", () => {
    const { sockets, latest, opened } = line(undefined, { timezone: "Asia/Kolkata" });
    latest().opens();
    latest().says({ type: "ready" });
    opened.check();
    latest().says({ type: "ready" });
    vi.advanceTimersByTime(ANSWER_MS);
    expect(latest().closed).toBe(false);
    expect(sockets).toHaveLength(1);
  });

  it("keeps redialling when a dial throws, as a server address it can't use does", () => {
    let dials = 0;
    const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    openDeviceLine({
      connection: () => SERVER,
      open: () => {
        dials += 1;
        throw new SyntaxError("Invalid URL");
      },
      hello: () => ({ device_id: "mac-1", name: "Mac", platform: "macos", connectors: [] }),
      answer: async () => ({ notes: [], more: false }),
      random: () => 0,
    });
    expect(dials).toBe(1);
    expect(() => vi.advanceTimersByTime(FIRST_WAIT_MS)).not.toThrow();
    expect(dials).toBe(2);
    expect(warn).toHaveBeenCalledWith(expect.stringContaining("Invalid URL"));
    warn.mockRestore();
  });

  it("tells a coding job's end, and hands on each ready and the engine's word that it heard", () => {
    const sockets: FakeSocket[] = [];
    const readied = vi.fn();
    const heard = vi.fn();
    const opened = openDeviceLine({
      connection: () => SERVER,
      open: (url, protocols, events) => {
        const socket = new FakeSocket(url, protocols, events);
        sockets.push(socket);
        return socket;
      },
      hello: () => ({ device_id: "mac-1", name: "Mac", platform: "macos", connectors: [] }),
      answer: async () => ({ notes: [], more: false }),
      random: () => 0,
      ready: readied,
      codingJobHeard: heard,
    });
    const [socket] = sockets;
    if (!socket) throw new Error("the line never dialled");
    socket.opens();
    socket.says({ type: "ready" });
    const job = {
      job_id: "job-0123456789abcdef01234567",
      state: "done" as const,
      folder: "~/Atlas/coding-jobs/job-0123456789abcdef01234567",
    };

    opened.codingJobEnded(job);
    socket.says({ type: "coding_job_heard", job_id: job.job_id });

    expect(readied).toHaveBeenCalledOnce();
    expect(socket.sent.at(-1)).toEqual({ type: "coding_job_ended", job });
    expect(heard).toHaveBeenCalledWith(job.job_id);
  });

  it("aborts an in-flight ask when the engine sends cancel and drops any late answer", async () => {
    let seenSignal: AbortSignal | undefined;
    let finish: ((result: DeviceResult) => void) | undefined;
    const answer = vi.fn(
      (_ask: DeviceAsk, signal?: AbortSignal) =>
        new Promise<DeviceResult>((resolve) => {
          seenSignal = signal;
          finish = resolve;
        }),
    );
    const { latest } = line(answer);
    latest().opens();
    latest().says({ type: "ready" });

    latest().says(ask);
    expect(seenSignal?.aborted).toBe(false);

    latest().says({ type: "cancel", id: ask.id });
    expect(seenSignal?.aborted).toBe(true);

    finish?.({ notes: [], more: false });
    await Promise.resolve();
    expect(latest().sent).toHaveLength(1);
  });

  it("stops for good when Atlas quits", () => {
    const { sockets, latest, opened } = line();
    opened.stop();

    expect(latest().closed).toBe(true);
    latest().drops();
    vi.advanceTimersByTime(LONGEST_WAIT_MS);
    expect(sockets).toHaveLength(1);
  });
});
