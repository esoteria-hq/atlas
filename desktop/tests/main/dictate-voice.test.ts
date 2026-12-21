// One take's voice socket from main.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FINAL_TEXT_WITHIN_MS } from "../../src/contract/generated";
import { voiceOpener } from "../../src/main/dictate/voice";

class ServerSocket {
  static readonly CONNECTING = 0;
  static readonly OPEN = 1;
  static readonly CLOSED = 3;
  static opened: ServerSocket[] = [];
  readyState = ServerSocket.CONNECTING;
  binaryType = "blob";
  readonly sent: unknown[] = [];
  onopen: (() => void) | null = null;
  onmessage: ((message: { data: unknown }) => void) | null = null;
  onclose: (() => void) | null = null;
  onerror: (() => void) | null = null;

  constructor(readonly url: string) {
    ServerSocket.opened.push(this);
    queueMicrotask(() => {
      this.readyState = ServerSocket.OPEN;
      this.onopen?.();
    });
  }

  send(frame: unknown): void {
    this.sent.push(frame);
  }

  close(): void {
    this.readyState = ServerSocket.CLOSED;
    this.onclose?.();
  }

  says(text: string): void {
    this.onmessage?.({ data: text });
  }
}

const SERVER = { serverUrl: "https://atlas.esoteria.ai", token: "mac-key" };

function openTake() {
  const failures: string[] = [];
  const partials: string[] = [];
  const heard: number[] = [];
  const take = voiceOpener(() => SERVER)(
    { takeId: "take-1", app: null },
    {
      onPartial: (text) => partials.push(text),
      onHeard: (ms) => heard.push(ms),
      onFailure: (code) => failures.push(code),
    },
  );
  const socket = ServerSocket.opened.at(-1);
  if (!socket) throw new Error("no voice socket opened");
  return { take, socket, failures, partials, heard };
}

beforeEach(() => {
  ServerSocket.opened = [];
  vi.stubGlobal("WebSocket", ServerSocket);
});
afterEach(() => vi.unstubAllGlobals());

describe("the voice socket's events", () => {
  it("an error in a code this app doesn't know fails the take with that code", async () => {
    const { take, socket, failures } = openTake();
    const stopped = take.stop();

    socket.says(JSON.stringify({ type: "error", code: "quota_exceeded" }));
    socket.close();

    await expect(stopped).rejects.toThrow("quota_exceeded");
    expect(failures).toEqual(["quota_exceeded"]);
  });

  it("an event this app doesn't know fails the take with its code", async () => {
    const { take, socket, failures } = openTake();
    const stopped = take.stop();

    socket.says(JSON.stringify({ type: "take.moved", code: "moved" }));
    socket.close();

    await expect(stopped).rejects.toThrow("moved");
    expect(failures).toEqual(["moved"]);
  });

  it("a final text without its take's id still ends the take with the words", async () => {
    const { take, socket, failures } = openTake();
    const stopped = take.stop();

    socket.says(JSON.stringify({ type: "transcript.final", text: "Draft a note to Acme" }));

    await expect(stopped).resolves.toBe("Draft a note to Acme");
    expect(failures).toEqual([]);
  });

  it("a final text 5 s after the key is let go is the take's text, not its first words", async () => {
    vi.useFakeTimers();
    try {
      const { take, socket, failures } = openTake();
      socket.says(JSON.stringify({ type: "transcript.partial", text: "Four." }));
      const stopped = take.stop();

      await vi.advanceTimersByTimeAsync(5_000);
      socket.says(
        JSON.stringify({
          type: "transcript.final",
          take_id: "take-1",
          text: "Four people from Acme join the call on Tuesday.",
        }),
      );

      await expect(stopped).resolves.toBe("Four people from Acme join the call on Tuesday.");
      expect(failures).toEqual([]);
    } finally {
      vi.useRealTimers();
    }
  });

  it("each part heard after the key is let go gives the take another full wait for its text", async () => {
    vi.useFakeTimers();
    try {
      const { take, socket, failures } = openTake();
      const stopped = take.stop();
      let settled = false;
      stopped.then(
        () => (settled = true),
        () => (settled = true),
      );

      for (let part = 1; part <= 4; part += 1) {
        await vi.advanceTimersByTimeAsync(FINAL_TEXT_WITHIN_MS - 1_000);
        socket.says(JSON.stringify({ type: "transcript.partial", text: `Part ${part}.` }));
      }
      await vi.advanceTimersByTimeAsync(FINAL_TEXT_WITHIN_MS - 1_000);
      expect(settled).toBe(false);
      socket.says(JSON.stringify({ type: "transcript.final", text: "Part 1. Part 2." }));

      await expect(stopped).resolves.toBe("Part 1. Part 2.");
      expect(failures).toEqual([]);
    } finally {
      vi.useRealTimers();
    }
  });

  it("no word from the engine for the whole wait still ends the take", async () => {
    vi.useFakeTimers();
    try {
      const { take } = openTake();
      const stopped = take.stop();
      const failed = expect(stopped).rejects.toThrow("no final text in time");

      await vi.advanceTimersByTimeAsync(FINAL_TEXT_WITHIN_MS);

      await failed;
    } finally {
      vi.useRealTimers();
    }
  });

  it("the wait for the final text stops once the text, a failure or a cancel comes", async () => {
    vi.useFakeTimers();
    try {
      for (const end of ["final", "error", "cancel"] as const) {
        const { take, socket } = openTake();
        const stopped = take.stop().catch(() => "");
        if (end === "final") socket.says(JSON.stringify({ type: "transcript.final", text: "Hi" }));
        if (end === "error")
          socket.says(JSON.stringify({ type: "error", code: "stt_unavailable" }));
        if (end === "cancel") take.cancel();
        await stopped;

        expect(vi.getTimerCount()).toBe(0);
      }
    } finally {
      vi.useRealTimers();
    }
  });

  it("how far the engine has heard with no words is told apart from the words heard", async () => {
    const { socket, partials, heard, failures } = openTake();

    socket.says(JSON.stringify({ type: "transcript.partial", text: "", heard_ms: 0 }));
    socket.says(JSON.stringify({ type: "transcript.partial", text: "", heard_ms: 2000 }));
    socket.says(JSON.stringify({ type: "transcript.partial", text: "Hi Sarah." }));

    expect(heard).toEqual([0, 2000]);
    expect(partials).toEqual(["Hi Sarah."]);
    expect(failures).toEqual([]);
  });

  it("a take cancelled while its text is awaited stops waiting at once", async () => {
    const { take } = openTake();
    const stopped = take.stop();

    take.cancel();

    await expect(stopped).rejects.toThrow("cancelled");
  });

  it("ignores startup status frames without failing the take", async () => {
    const { take, socket, failures, partials } = openTake();

    socket.says(JSON.stringify({ type: "status", status: "warming" }));
    socket.says(JSON.stringify({ type: "status", status: "listening" }));
    socket.says(JSON.stringify({ type: "transcript.partial", text: "Ready" }));
    const stopped = take.stop();
    socket.says(JSON.stringify({ type: "transcript.final", take_id: "take-1", text: "Ready now" }));

    await expect(stopped).resolves.toBe("Ready now");
    expect(partials).toEqual(["Ready"]);
    expect(failures).toEqual([]);
  });

  it("a frame that isn't JSON is passed over, and the take goes on", async () => {
    const { take, socket, failures, partials } = openTake();

    socket.says("{ not json");
    socket.says(JSON.stringify({ type: "transcript.partial", text: "Draft" }));
    const stopped = take.stop();
    socket.says(JSON.stringify({ type: "transcript.final", take_id: "take-1", text: "Draft it" }));

    await expect(stopped).resolves.toBe("Draft it");
    expect(partials).toEqual(["Draft"]);
    expect(failures).toEqual([]);
  });

  it.each([
    ["a list", "[]"],
    ["text", '"transcript.final"'],
    ["a final whose words aren't text", JSON.stringify({ type: "transcript.final", text: 5 })],
  ])("a frame in another shape fails the take: %s", async (_, text) => {
    const { take, socket, failures } = openTake();
    const stopped = take.stop();

    socket.says(text);
    socket.close();

    await expect(stopped).rejects.toThrow();
    expect(failures).toHaveLength(1);
    expect(failures).not.toEqual(["disconnected"]);
  });

  it("fails a stalled handshake after 5 s instead of buffering audio until release", async () => {
    vi.useFakeTimers();
    try {
      class HangingSocket {
        static readonly CONNECTING = 0;
        static readonly OPEN = 1;
        static readonly CLOSED = 3;
        readyState = HangingSocket.CONNECTING;
        binaryType = "blob";
        closed = false;
        onopen: (() => void) | null = null;
        onmessage: ((message: { data: unknown }) => void) | null = null;
        onclose: (() => void) | null = null;
        onerror: (() => void) | null = null;
        send(): void {}
        close(): void {
          this.closed = true;
          this.readyState = HangingSocket.CLOSED;
          this.onclose?.();
        }
      }
      vi.stubGlobal("WebSocket", HangingSocket);
      const failures: string[] = [];
      const take = voiceOpener(() => SERVER)(
        { takeId: "hang-1", app: null },
        { onPartial: () => {}, onFailure: (code) => failures.push(code) },
      );
      take.sendAudio(new ArrayBuffer(1600));

      await vi.advanceTimersByTimeAsync(4_999);
      expect(failures).toEqual([]);

      await vi.advanceTimersByTimeAsync(1);
      expect(failures).toEqual(["disconnected"]);
    } finally {
      vi.useRealTimers();
    }
  });
});
