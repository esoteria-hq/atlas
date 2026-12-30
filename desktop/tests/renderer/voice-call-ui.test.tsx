// Voice chat UI tests: morphing Send/Voice button, idle-empty dock, live bar + upward popover,
// floating pill when navigating away, zero captions/transcript wording, and quiet receipt.
// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { SpeechView } from "../../src/contract/generated";
import type { EngineClient } from "../../src/shared/engine-client";
import { EngineContext } from "../../src/renderer/api/engine-context";
import { SendKey, VoiceSwitch } from "../../src/renderer/app/session/composer-controls";
import {
  VoiceCallComposerDock,
  VoiceCallFloatingPill,
} from "../../src/renderer/app/voice/VoiceCallDock";
import { createNavigator, NavigatorContext } from "../../src/renderer/store/nav";
import {
  $voiceCall,
  resetVoiceCallStore,
  startVoiceCall,
} from "../../src/renderer/store/voice-call";

const SPEECH_DATA: SpeechView = {
  chosen: "nemotron-multilingual",
  local: [],
  cloud: [],
  language: "auto",
  voice: "af_heart",
  languages: [
    { code: "auto", name: "Auto-detect" },
    { code: "en", name: "English" },
    { code: "hi", name: "Hindi" },
  ],
  voices: [{ id: "af_heart", name: "Heart", note: "Warm · Female" }],
  tts: {
    chosen: "kokoro-82m-onnx",
    voice: "af_heart",
    local: {
      id: "kokoro-82m-onnx",
      name: "Kokoro",
      summary: "Local voice",
      bytes: 100_000_000,
      state: "installed",
      voices: [
        { id: "af_heart", name: "Heart", note: "Warm · Female" },
        { id: "am_fenrir", name: "Fenrir", note: "Deep · Male" },
      ],
    },
    server: {},
    cloud: {
      id: "deepgram-aura-2",
      name: "Deepgram Aura-2",
      available: false,
      voices: [],
    },
  },
};

function fakeEngine(): EngineClient {
  return {
    request: vi.fn(async (method: string) => {
      if (method === "speech.get") return SPEECH_DATA;
      return {};
    }),
    voiceCallSocket: vi.fn(async () => null),
  } as unknown as EngineClient;
}

function renderWithProviders(
  ui: React.ReactNode,
  { initialSection = "session" as const, initialId = "sess-priya" } = {},
) {
  sessionStorage.clear();
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  queryClient.setQueryData(["speech"], SPEECH_DATA);
  const navigator = createNavigator("home");
  navigator.go(initialSection, initialId ? { id: initialId } : undefined);
  const engine = fakeEngine();
  const rendered = render(
    <QueryClientProvider client={queryClient}>
      <EngineContext value={engine}>
        <NavigatorContext value={navigator}>{ui}</NavigatorContext>
      </EngineContext>
    </QueryClientProvider>,
  );
  return { ...rendered, navigator, engine };
}

afterEach(() => {
  cleanup();
  resetVoiceCallStore();
});

describe("SendKey voice morph", () => {
  it("shows the dark circular Voice button when empty and morphs to Send + subtle voice switch when typing", () => {
    const onToggle = vi.fn();
    const { rerender, container } = render(
      <SendKey
        canStop={false}
        stopping={false}
        disabled={false}
        ready={false}
        onStop={vi.fn()}
        voiceCall={{
          label: "Talk to Priya Ops",
          active: false,
          starting: false,
          onToggle,
        }}
      />,
    );

    // Empty input: primary circular button is Voice Chat (no Send button).
    const startBtn = screen.getByRole("button", { name: "Talk to Priya Ops" });
    expect(startBtn).toHaveAttribute("data-variant", "primary");
    expect(screen.queryByRole("button", { name: "Send" })).toBeNull();
    fireEvent.click(startBtn);
    expect(onToggle).toHaveBeenCalledTimes(1);

    // Typing input: morphs to primary Send button + a faint voice switch that stands before the
    // other keys.
    const voiceCall = { label: "Talk to Priya Ops", active: false, starting: false, onToggle };
    rerender(
      <>
        <VoiceSwitch voiceCall={voiceCall} disabled={false} />
        <SendKey
          canStop={false}
          stopping={false}
          disabled={false}
          ready
          onStop={vi.fn()}
          voiceCall={voiceCall}
        />
      </>,
    );

    const sendBtn = screen.getByRole("button", { name: "Send" });
    expect(sendBtn).toHaveAttribute("data-variant", "primary");
    expect(sendBtn).toHaveAttribute("type", "submit");
    const subtleSwitch = container.querySelector("[data-voice-call-switch]");
    expect(subtleSwitch).toBeTruthy();
    if (subtleSwitch) fireEvent.click(subtleSwitch);
    expect(onToggle).toHaveBeenCalledTimes(2);
  });
});

describe("SendKey beside a card that waits", () => {
  it("gives the one black key to the card", () => {
    render(
      <SendKey canStop={false} stopping={false} disabled={false} ready quiet onStop={vi.fn()} />,
    );
    expect(screen.getByRole("button", { name: "Send" })).toHaveAttribute("data-variant", "quiet");
  });
});

describe("VoiceCallComposerDock", () => {
  it("renders nothing above the composer while idle", () => {
    const { container } = renderWithProviders(<VoiceCallComposerDock sessionId="sess-priya" />);
    expect(container.innerHTML).toBe("");
  });

  it("renders the compact dark live bar with upward Voice settings popover and no captions", () => {
    $voiceCall.set({
      active: {
        callId: "call-live-1",
        sessionId: "sess-priya",
        teammateId: "tm-priya",
        agentName: "Priya Ops",
        avatarColor: "teal",
        phase: "speaking",
        muted: false,
        startedAt: Date.now() - 75_000,
        elapsedSeconds: 75,
        voice: "af_heart",
        speed: 1,
        language: "auto",
        ttsBackend: "kokoro-82m-onnx",
        inputLevel: 0.1,
        outputLevel: 0.65,
        workSummary: null,
        error: null,
      },
      receipts: {},
    });

    const { container } = renderWithProviders(<VoiceCallComposerDock sessionId="sess-priya" />);

    expect(container.querySelector("[data-voice-call-bar]")).toBeTruthy();
    expect(screen.getByText("Priya Ops")).toBeTruthy();
    expect(screen.getByText("01:15")).toBeTruthy();
    expect(screen.getByText("Speaking · Heart 1.0x (local)")).toBeTruthy();
    expect(container.textContent?.toLowerCase()).not.toContain("transcript");
    expect(container.textContent?.toLowerCase()).not.toContain("caption");

    fireEvent.click(screen.getByRole("button", { name: "Voice" }));
    expect(screen.getByRole("dialog", { name: "Voice settings" })).toBeTruthy();
    expect(screen.getByText("Local · Free")).toBeTruthy();
    expect(screen.getByRole("button", { name: "1.25x" })).toBeTruthy();
    expect(screen.getByLabelText("Voice")).toBeTruthy();
    expect(screen.getByLabelText("Language")).toBeTruthy();
  });

  it("shows a subtle one-line receipt after ending without any transcript button", () => {
    $voiceCall.set({
      active: null,
      receipts: {
        "sess-priya": {
          callId: "call-done-1",
          sessionId: "sess-priya",
          agentName: "Priya Ops",
          durationMs: 138_000,
          endedAt: Date.now(),
        },
      },
    });

    const { container } = renderWithProviders(<VoiceCallComposerDock sessionId="sess-priya" />);

    expect(screen.getByText("Voice chat with Priya Ops · 2m 18s")).toBeTruthy();
    expect(container.textContent?.toLowerCase()).not.toContain("transcript");

    fireEvent.click(screen.getByRole("button", { name: "Dismiss voice chat notice" }));
    expect(screen.queryByText("Voice chat with Priya Ops · 2m 18s")).toBeNull();
  });

  it("keeps server errors visible when state returns to listening and clears on speaking", async () => {
    const socketBox: { onmessage: ((event: { data: unknown }) => void) | null } = {
      onmessage: null,
    };
    class FakeSocket {
      static readonly CONNECTING = 0;
      static readonly OPEN = 1;
      static readonly CLOSED = 3;
      readyState = 0;
      binaryType = "arraybuffer";
      onopen: (() => void) | null = null;
      onerror: (() => void) | null = null;
      onclose: (() => void) | null = null;
      private handler: ((event: { data: unknown }) => void) | null = null;
      constructor() {
        queueMicrotask(() => {
          this.readyState = 1;
          this.onopen?.();
        });
      }
      set onmessage(fn: ((event: { data: unknown }) => void) | null) {
        this.handler = fn;
        socketBox.onmessage = fn;
      }
      get onmessage() {
        return this.handler;
      }
      send() {}
      close() {
        this.readyState = 3;
        this.onclose?.();
      }
    }

    vi.stubGlobal("WebSocket", FakeSocket);
    vi.stubGlobal("navigator", {
      mediaDevices: {
        getUserMedia: vi.fn(async () => ({ getTracks: () => [{ stop: vi.fn() }] })),
      },
    });
    vi.stubGlobal(
      "AudioContext",
      vi.fn(function () {
        return {
          state: "running",
          resume: vi.fn(async () => {}),
          close: vi.fn(async () => {}),
          audioWorklet: { addModule: vi.fn(async () => {}) },
          createMediaStreamSource: vi.fn(() => ({ connect: vi.fn(), disconnect: vi.fn() })),
        };
      }),
    );
    vi.stubGlobal(
      "AudioWorkletNode",
      class {
        disconnect = vi.fn();
        port = { onmessage: null, postMessage: vi.fn() };
      },
    );

    const engine = {
      ...fakeEngine(),
      voiceCallSocket: vi.fn(async () => ({
        url: "ws://127.0.0.1:8700/voice/call",
        protocols: ["atlas-token"],
      })),
    } as unknown as EngineClient;

    try {
      await startVoiceCall({
        engine,
        sessionId: "sess-priya",
        agentName: "Atlas",
      });
      renderWithProviders(<VoiceCallComposerDock sessionId="sess-priya" />);

      act(() => {
        socketBox.onmessage?.({
          data: JSON.stringify({
            type: "error",
            code: "model_error",
            message: "Codex isn't signed in.",
          }),
        });
        socketBox.onmessage?.({
          data: JSON.stringify({ type: "state", state: "listening" }),
        });
      });

      expect(screen.getByText("Codex isn't signed in.")).toBeTruthy();

      act(() => {
        socketBox.onmessage?.({
          data: JSON.stringify({ type: "state", state: "speaking" }),
        });
      });
      expect(screen.queryByText("Codex isn't signed in.")).toBeNull();
    } finally {
      vi.unstubAllGlobals();
    }
  });
});

describe("VoiceCallFloatingPill", () => {
  it("stays hidden on the active session and appears with Return when navigating elsewhere", () => {
    $voiceCall.set({
      active: {
        callId: "call-pill-1",
        sessionId: "sess-priya",
        teammateId: "tm-priya",
        agentName: "Priya Ops",
        avatarColor: "teal",
        phase: "listening",
        muted: false,
        startedAt: Date.now() - 40_000,
        elapsedSeconds: 40,
        voice: "af_heart",
        speed: 1,
        language: "auto",
        ttsBackend: "kokoro-82m-onnx",
        inputLevel: 0.2,
        outputLevel: 0,
        workSummary: null,
        error: null,
      },
      receipts: {},
    });

    const { navigator } = renderWithProviders(<VoiceCallFloatingPill />, {
      initialSection: "session",
      initialId: "sess-priya",
    });

    expect(screen.queryByLabelText("Active voice chat with Priya Ops")).toBeNull();

    act(() => {
      navigator.go("approvals");
    });
    expect(screen.getByLabelText("Active voice chat with Priya Ops")).toBeTruthy();
    expect(screen.getByText("00:40")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Return" }));
    expect(navigator.$nav.get().section).toBe("session");
    expect(navigator.$nav.get().id).toBe("sess-priya");
    expect(screen.queryByLabelText("Active voice chat with Priya Ops")).toBeNull();
  });
});
