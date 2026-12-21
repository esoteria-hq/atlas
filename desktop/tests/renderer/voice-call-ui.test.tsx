// Minimal voice chat UI tests: composer-docked controls, upward settings popover, floating pill,
// zero captions/transcript wording, and subtle post-session receipt.
// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { SpeechView, TeammateView } from "../../src/contract/generated";
import type { EngineClient } from "../../src/shared/engine-client";
import { EngineContext } from "../../src/renderer/api/engine-context";
import {
  VoiceCallComposerDock,
  VoiceCallFloatingPill,
} from "../../src/renderer/app/voice/VoiceCallDock";
import { createNavigator, NavigatorContext } from "../../src/renderer/store/nav";
import { $voiceCall, resetVoiceCallStore } from "../../src/renderer/store/voice-call";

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

const TEAMMATE: TeammateView = {
  id: "tm-priya",
  name: "Priya Ops",
  label: "Ops",
  description: "Follows up on open deals",
  session_id: "sess-priya",
  avatar_color: "teal",
  avatar_shape: "circle",
  is_primary: false,
  pinned: false,
  hidden: false,
  working: false,
  waiting_count: 0,
  created_at: 1_700_000_000,
  updated_at: 1_700_000_000,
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

describe("VoiceCallComposerDock", () => {
  it("shows Talk to <Name> on Teammates and Talk live on Normal Chats with zero transcript wording", () => {
    const { rerender, container } = renderWithProviders(
      <VoiceCallComposerDock
        sessionId="sess-priya"
        teammate={TEAMMATE}
        ensureSession={async () => "sess-priya"}
      />,
    );

    expect(screen.getByRole("button", { name: "Talk to Priya Ops" })).toBeTruthy();
    expect(container.textContent?.toLowerCase()).not.toContain("transcript");
    expect(container.textContent?.toLowerCase()).not.toContain("caption");

    rerender(
      <QueryClientProvider client={new QueryClient()}>
        <EngineContext value={fakeEngine()}>
          <NavigatorContext value={createNavigator("session")}>
            <VoiceCallComposerDock
              sessionId={null}
              teammate={null}
              centered
              ensureSession={async () => "sess-direct"}
            />
          </NavigatorContext>
        </EngineContext>
      </QueryClientProvider>,
    );

    expect(screen.getByRole("button", { name: "Talk live" })).toBeTruthy();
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

    const { container } = renderWithProviders(
      <VoiceCallComposerDock
        sessionId="sess-priya"
        teammate={TEAMMATE}
        ensureSession={async () => "sess-priya"}
      />,
    );

    expect(container.querySelector("[data-voice-call-bar]")).toBeTruthy();
    expect(screen.getByText("Priya Ops")).toBeTruthy();
    expect(screen.getByText("01:15")).toBeTruthy();
    expect(screen.getByText("Speaking · Heart 1.0x (local)")).toBeTruthy();
    expect(container.textContent?.toLowerCase()).not.toContain("transcript");
    expect(container.textContent?.toLowerCase()).not.toContain("caption");

    // Open upward Voice settings popover.
    fireEvent.click(screen.getByRole("button", { name: "Voice" }));
    const dialog = screen.getByRole("dialog", { name: "Voice settings" });
    expect(dialog).toBeTruthy();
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

    const { container } = renderWithProviders(
      <VoiceCallComposerDock
        sessionId="sess-priya"
        teammate={TEAMMATE}
        ensureSession={async () => "sess-priya"}
      />,
    );

    expect(screen.getByText("Voice chat with Priya Ops · 2m 18s")).toBeTruthy();
    expect(container.textContent?.toLowerCase()).not.toContain("transcript");

    fireEvent.click(screen.getByRole("button", { name: "Dismiss voice chat notice" }));
    expect(screen.queryByText("Voice chat with Priya Ops · 2m 18s")).toBeNull();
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

    // Hidden while viewing the active session.
    expect(screen.queryByLabelText("Active voice chat with Priya Ops")).toBeNull();

    // Navigate away to Needs you -> floating pill appears!
    act(() => {
      navigator.go("approvals");
    });
    expect(screen.getByLabelText("Active voice chat with Priya Ops")).toBeTruthy();
    expect(screen.getByText("00:40")).toBeTruthy();

    // Clicking Return jumps straight back to Priya Ops's session and hides the pill.
    fireEvent.click(screen.getByRole("button", { name: "Return" }));
    expect(navigator.$nav.get().section).toBe("session");
    expect(navigator.$nav.get().id).toBe("sess-priya");
    expect(screen.queryByLabelText("Active voice chat with Priya Ops")).toBeNull();
  });
});
