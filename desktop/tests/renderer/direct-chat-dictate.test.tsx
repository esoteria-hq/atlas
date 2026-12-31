// Desktop inline dictation in the composer and Home AskBox over /voice/dictate:
// live-streaming partial transcripts in the prompt field, monochrome controls (no capsule),
// Cmd/Ctrl+D toggle, Escape/Cancel rollback, Enter-to-send, and real error surfacing.
import { act, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, statuses, reachAtlas } from "./open-main-window";
import { engineDoes, openSessionPage, sessionLog } from "./open-session";

interface FakeSocketHarness {
  sockets: FakeDictateSocket[];
  sentFrames: string[];
  trackStop: ReturnType<typeof vi.fn>;
  workletPostMessage: ReturnType<typeof vi.fn>;
  emitPartial: (text: string) => void;
  emitStatus: (status: "warming" | "listening") => void;
  emitError: (code: string) => void;
  restore: () => void;
}

class FakeDictateSocket {
  static readonly OPEN = 1;
  readyState = 1;
  binaryType = "arraybuffer";
  onopen: (() => void) | null = null;
  onerror: (() => void) | null = null;
  onmessage: ((event: { data: string }) => void) | null = null;
  onclose: (() => void) | null = null;

  constructor(
    public readonly url: string,
    public readonly protocols: string[],
    private readonly onSend: (data: string, socket: FakeDictateSocket) => void,
    sockets: FakeDictateSocket[],
  ) {
    sockets.push(this);
    queueMicrotask(() => this.onopen?.());
  }

  send(data: string | ArrayBuffer) {
    if (typeof data !== "string") return;
    this.onSend(data, this);
  }

  close() {
    this.readyState = 3;
    this.onclose?.();
  }
}

function installDictateHarness(finalText = "Send the Q4 deck"): FakeSocketHarness {
  const sockets: FakeDictateSocket[] = [];
  const sentFrames: string[] = [];
  const trackStop = vi.fn();
  const workletPostMessage = vi.fn();

  const originalWs = globalThis.WebSocket;
  const originalMedia = navigator.mediaDevices;
  const originalAudioContext = globalThis.AudioContext;
  const originalWorkletNode = globalThis.AudioWorkletNode;

  const WrappedSocket = class extends FakeDictateSocket {
    constructor(url: string, protocols: string[]) {
      super(
        url,
        protocols,
        (data, socket) => {
          sentFrames.push(data);
          const parsed = JSON.parse(data) as { type?: string };
          if (parsed.type === "stop") {
            queueMicrotask(() =>
              socket.onmessage?.({
                data: JSON.stringify({ type: "transcript.final", text: finalText }),
              }),
            );
          }
        },
        sockets,
      );
    }
  };

  Object.defineProperty(globalThis, "WebSocket", { value: WrappedSocket, configurable: true });
  Object.defineProperty(navigator, "mediaDevices", {
    value: {
      getUserMedia: vi.fn().mockResolvedValue({ getTracks: () => [{ stop: trackStop }] }),
    },
    configurable: true,
  });
  Object.defineProperty(globalThis, "AudioContext", {
    value: class FakeAudioContext {
      state = "running";
      resume = vi.fn().mockResolvedValue(undefined);
      audioWorklet = { addModule: vi.fn().mockResolvedValue(undefined) };
      createMediaStreamSource = vi.fn().mockReturnValue({ connect: vi.fn() });
      close = vi.fn().mockResolvedValue(undefined);
    },
    configurable: true,
  });
  Object.defineProperty(globalThis, "AudioWorkletNode", {
    value: class FakeWorkletNode {
      port: {
        onmessage: ((event: { data: unknown }) => void) | null;
        postMessage: (msg: unknown) => void;
      } = {
        onmessage: null,
        postMessage: (msg: unknown) => {
          workletPostMessage(msg);
          if (
            typeof msg === "object" &&
            msg !== null &&
            "kind" in msg &&
            (msg as { kind?: unknown }).kind === "drain"
          ) {
            queueMicrotask(() =>
              this.port.onmessage?.({ data: { kind: "drained", takeId: "inline" } }),
            );
          }
        },
      };
    },
    configurable: true,
  });

  return {
    sockets,
    sentFrames,
    trackStop,
    workletPostMessage,
    emitPartial: (text: string) => {
      act(() => {
        sockets.at(-1)?.onmessage?.({
          data: JSON.stringify({ type: "transcript.partial", text }),
        });
      });
    },
    emitStatus: (status: "warming" | "listening") => {
      act(() => {
        sockets.at(-1)?.onmessage?.({
          data: JSON.stringify({ type: "status", status }),
        });
      });
    },
    emitError: (code: string) => {
      act(() => {
        const sock = sockets.at(-1);
        sock?.onmessage?.({ data: JSON.stringify({ type: "error", code }) });
        sock?.close();
      });
    },
    restore: () => {
      Object.defineProperty(globalThis, "WebSocket", { value: originalWs, configurable: true });
      Object.defineProperty(navigator, "mediaDevices", {
        value: originalMedia,
        configurable: true,
      });
      Object.defineProperty(globalThis, "AudioContext", {
        value: originalAudioContext,
        configurable: true,
      });
      Object.defineProperty(globalThis, "AudioWorkletNode", {
        value: originalWorkletNode,
        configurable: true,
      });
    },
  };
}

describe("direct chat inline dictation", () => {
  it("streams live partials straight into Home AskBox in monochrome style and commits final text on stop", async () => {
    const engine = new FakeEngine();
    const { user } = await openMainWindow({ engine });
    expect(window.atlas.voice).toBeUndefined();

    const harness = installDictateHarness("Send the Q4 deck.");
    try {
      reachAtlas();
      const box = screen.getByRole("textbox", { name: "Ask Atlas" });
      await user.type(box, "Urgent:");

      const micBtn = screen.getByRole("button", { name: "Talk" });
      expect(micBtn).toHaveAttribute("aria-pressed", "false");
      await user.click(micBtn);

      const stopMicBtn = await screen.findByRole("button", { name: "Stop and type it in" });
      expect(stopMicBtn).toHaveAttribute("aria-pressed", "true");
      expect(stopMicBtn).toHaveTextContent("0:00");
      expect(stopMicBtn.className).not.toContain("text-rec");
      expect(screen.getByRole("button", { name: "Cancel dictation" })).toBeInTheDocument();
      expect(harness.sockets[0]?.url).toMatch(/\/voice\/dictate$/);

      harness.emitPartial("Send the");
      expect(box).toHaveValue("Urgent: Send the");

      harness.emitPartial("Send the Q4 deck");
      expect(box).toHaveValue("Urgent: Send the Q4 deck");

      await user.click(stopMicBtn);
      await waitFor(() => expect(box).toHaveValue("Urgent: Send the Q4 deck."));
      expect(screen.getByRole("button", { name: "Talk" })).toHaveAttribute("aria-pressed", "false");
      expect(harness.trackStop).toHaveBeenCalled();
      expect(harness.sentFrames.some((frame) => frame.includes('"type":"start"'))).toBe(true);
      expect(harness.sentFrames.some((frame) => frame.includes('"type":"stop"'))).toBe(true);
    } finally {
      harness.restore();
    }
  });

  it("supports Cmd/Ctrl+D toggle, live partials, Escape cancel rollback, and Enter-to-send in chat Composer", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    const harness = installDictateHarness("Check Acme renewal status.");

    try {
      const box = messageBox();
      await user.type(box, "Quick note:");

      // Start with Ctrl+D while focused in the composer.
      await user.keyboard("{Control>}d{/Control}");
      await screen.findByRole("button", { name: "Stop and type it in" });

      harness.emitPartial("Check Acme");
      expect(box).toHaveValue("Quick note: Check Acme");

      // Escape cancels and restores the pre-dictation draft.
      await user.keyboard("{Escape}");
      await waitFor(() =>
        expect(screen.queryByRole("button", { name: "Stop and type it in" })).toBeNull(),
      );
      expect(box).toHaveValue("Quick note:");
      expect(harness.sentFrames.some((frame) => frame.includes('"type":"cancel"'))).toBe(true);

      // Start again, stream a partial, and press Enter while recording to stop & send.
      await user.click(screen.getByRole("button", { name: "Talk" }));
      await screen.findByRole("button", { name: "Stop and type it in" });
      harness.emitPartial("Check Acme renewal");
      expect(box).toHaveValue("Quick note: Check Acme renewal");

      await user.type(box, "{Enter}");
      const run = await engine.nextRun();
      expect(
        within(sessionLog()).getByText("Quick note: Check Acme renewal status."),
      ).toBeVisible();
      await engineDoes(() => run.complete("Acme renews next month."));
    } finally {
      harness.restore();
    }
  });

  it("surfaces real engine dictation errors immediately and resets listening state", async () => {
    const engine = new FakeEngine();
    const { user } = await openMainWindow({ engine });
    const harness = installDictateHarness();

    try {
      reachAtlas();
      const box = screen.getByRole("textbox", { name: "Ask Atlas" });
      await user.type(box, "Keep me");
      await user.click(screen.getByRole("button", { name: "Talk" }));
      await screen.findByRole("button", { name: "Stop and type it in" });

      harness.emitPartial("partial before error");
      expect(box).toHaveValue("Keep me partial before error");

      harness.emitError("stt_key_refused");

      await waitFor(() =>
        expect(screen.queryByRole("button", { name: "Stop and type it in" })).toBeNull(),
      );
      expect(box).toHaveValue("Keep me");
      expect(statuses()).toContain("Your speech key didn't work.");
    } finally {
      harness.restore();
    }
  });

  it("shows Warming… while the local speech server boots and resumes ticking when listening", async () => {
    const engine = new FakeEngine();
    const { user } = await openMainWindow({ engine });
    const harness = installDictateHarness("Warmed up words.");

    try {
      reachAtlas();
      const box = screen.getByRole("textbox", { name: "Ask Atlas" });
      await user.click(screen.getByRole("button", { name: "Talk" }));
      const stopBtn = await screen.findByRole("button", { name: "Stop and type it in" });

      harness.emitStatus("warming");
      expect(stopBtn).toHaveTextContent("Warming…");
      expect(box).toHaveAttribute("placeholder", "Warming up speech…");

      harness.emitStatus("listening");
      expect(stopBtn).toHaveTextContent("0:00");
      expect(box).toHaveAttribute("placeholder", "Listening…");

      harness.emitPartial("Warmed up");
      expect(box).toHaveValue("Warmed up");

      await user.click(stopBtn);
      await waitFor(() => expect(box).toHaveValue("Warmed up words."));
    } finally {
      harness.restore();
    }
  });
});
