// Desktop inline dictation in the Design 1 composer over /voice/dictate.
import { screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";

describe("direct chat inline dictation", () => {
  it("toggles desktop inline dictation over /voice/dictate and appends transcribed words", async () => {
    const engine = new FakeEngine();
    const { user } = await openMainWindow({ engine });
    expect(window.atlas.voice).toBeUndefined();

    const sockets: FakeDictateSocket[] = [];
    const sentFrames: string[] = [];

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
      ) {
        sockets.push(this);
        queueMicrotask(() => this.onopen?.());
      }

      send(data: string | ArrayBuffer) {
        if (typeof data !== "string") return;
        sentFrames.push(data);
        const parsed = JSON.parse(data) as { type?: string };
        if (parsed.type === "stop") {
          queueMicrotask(() =>
            this.onmessage?.({
              data: JSON.stringify({ type: "transcript.final", text: "Send the Q4 deck" }),
            }),
          );
        }
      }

      close() {
        this.readyState = 3;
      }
    }

    const originalWs = globalThis.WebSocket;
    const originalMedia = navigator.mediaDevices;
    const originalAudioContext = globalThis.AudioContext;
    const originalWorkletNode = globalThis.AudioWorkletNode;

    const trackStop = vi.fn();
    Object.defineProperty(globalThis, "WebSocket", {
      value: FakeDictateSocket,
      configurable: true,
    });
    Object.defineProperty(navigator, "mediaDevices", {
      value: {
        getUserMedia: vi.fn().mockResolvedValue({ getTracks: () => [{ stop: trackStop }] }),
      },
      configurable: true,
    });
    Object.defineProperty(globalThis, "AudioContext", {
      value: class FakeAudioContext {
        audioWorklet = { addModule: vi.fn().mockResolvedValue(undefined) };
        createMediaStreamSource = vi.fn().mockReturnValue({ connect: vi.fn() });
        close = vi.fn().mockResolvedValue(undefined);
      },
      configurable: true,
    });
    Object.defineProperty(globalThis, "AudioWorkletNode", {
      value: class FakeWorkletNode {
        port = { onmessage: null, postMessage: vi.fn() };
      },
      configurable: true,
    });

    try {
      const micBtn = screen.getByRole("button", { name: "Talk" });
      expect(micBtn).toHaveAttribute("aria-pressed", "false");
      await user.click(micBtn);

      const stopMicBtn = await screen.findByRole("button", { name: "Stop and type it in" });
      expect(stopMicBtn).toHaveAttribute("aria-pressed", "true");
      expect(stopMicBtn).toHaveTextContent("0:00");
      expect(sockets[0]?.url).toMatch(/\/voice\/dictate$/);

      await user.click(stopMicBtn);
      await waitFor(() =>
        expect(screen.getByRole("textbox", { name: "Ask Atlas" })).toHaveValue("Send the Q4 deck"),
      );
      expect(screen.getByRole("button", { name: "Talk" })).toHaveAttribute("aria-pressed", "false");
      expect(trackStop).toHaveBeenCalled();
      expect(sentFrames.some((frame) => frame.includes('"type":"start"'))).toBe(true);
      expect(sentFrames.some((frame) => frame.includes('"type":"stop"'))).toBe(true);
    } finally {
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
    }
  });
});
