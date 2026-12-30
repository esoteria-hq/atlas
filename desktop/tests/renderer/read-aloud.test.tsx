// Read aloud / Stop reading on assistant replies.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  $dictationActive,
  $readAloud,
  plainTextForSpeech,
  resetReadAloud,
} from "../../src/renderer/store/read-aloud";
import { $voiceCall, resetVoiceCallStore } from "../../src/renderer/store/voice-call";
import { FakeEngine } from "./fake-engine";
import { openFromRail, openSessionPage, sessionLog } from "./open-session";

let played: string[] = [];
let createdAudio: HTMLAudioElement[] = [];
const audioOf = new Map<string, string>();
const originalAudio = globalThis.Audio;

beforeEach(() => {
  played = [];
  createdAudio = [];
  audioOf.clear();
  resetReadAloud();
  resetVoiceCallStore();
  $dictationActive.set(0);

  let made = 0;
  class ReadAloudURL extends URL {
    static override createObjectURL = (blob: Blob) => {
      const url = `blob:read-aloud-${++made}`;
      void blob.text().then((words) => audioOf.set(url, words));
      return url;
    };
    static override revokeObjectURL = vi.fn();
  }
  vi.stubGlobal("URL", ReadAloudURL);

  class FakeAudioElement extends originalAudio {
    constructor(src?: string) {
      super(src);
      createdAudio.push(this);
    }
  }
  vi.stubGlobal("Audio", FakeAudioElement);

  vi.spyOn(HTMLMediaElement.prototype, "play").mockImplementation(async function (
    this: HTMLMediaElement,
  ) {
    await waitFor(() => expect(audioOf.has(this.src)).toBe(true));
    played.push(audioOf.get(this.src) ?? "");
  });
  vi.spyOn(HTMLMediaElement.prototype, "pause").mockImplementation(() => undefined);
});

afterEach(() => {
  resetReadAloud();
  resetVoiceCallStore();
  $dictationActive.set(0);
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("plainTextForSpeech", () => {
  it("strips markdown links, formatting, and fenced code markers into speakable text", () => {
    const cleaned = plainTextForSpeech(
      "## Summary\n\nCheck **bold** and [the brief](https://example.com) with [Morning Brief](atlas-skill:bundled:morning-brief).",
    );
    expect(cleaned).toBe("Summary Check bold and the brief with Morning Brief.");
  });
});

describe("Read aloud on assistant replies", () => {
  it("reads aloud via the reply more menu, plays one reply at a time, and stops cleanly", async () => {
    const engine = new FakeEngine();
    engine.seed(
      "chat-1",
      [
        ["rep", "First question"],
        ["atlas", "First assistant answer."],
        ["rep", "Second question"],
        ["atlas", "Second assistant answer."],
      ],
      "Read aloud chat",
    );

    const { user } = await openSessionPage(engine);
    await openFromRail("Read aloud chat");
    await waitFor(() =>
      expect(within(sessionLog()).getByText("First assistant answer.")).toBeVisible(),
    );

    const replies = [...sessionLog().querySelectorAll<HTMLElement>('article[data-role="atlas"]')];
    expect(replies).toHaveLength(2);
    const [firstReply, secondReply] = replies;
    if (!firstReply || !secondReply) throw new Error("expected two replies");

    await user.click(within(firstReply).getByRole("button", { name: "More actions" }));
    await user.click(await screen.findByRole("menuitem", { name: "Read aloud" }));

    await waitFor(() => expect(played).toEqual(["First assistant answer."]));
    expect($readAloud.get().status).toBe("playing");

    // Re-opening the first reply's menu shows Stop reading.
    await user.click(within(firstReply).getByRole("button", { name: "More actions" }));
    expect(await screen.findByRole("menuitem", { name: "Stop reading" })).toBeVisible();
    await user.keyboard("{Escape}");

    // Starting Read aloud on the second reply stops the first and plays the second.
    await user.click(within(secondReply).getByRole("button", { name: "More actions" }));
    await user.click(await screen.findByRole("menuitem", { name: "Read aloud" }));

    await waitFor(() =>
      expect(played).toEqual(["First assistant answer.", "Second assistant answer."]),
    );
    expect(HTMLMediaElement.prototype.pause).toHaveBeenCalled();

    // Clicking Stop reading stops playback cleanly.
    await user.click(within(secondReply).getByRole("button", { name: "More actions" }));
    await user.click(await screen.findByRole("menuitem", { name: "Stop reading" }));
    expect($readAloud.get()).toEqual({ status: "idle" });
  });

  it("plays multiple segments in sequence until finished", async () => {
    const engine = new FakeEngine();
    const longAnswer = `${"Important update sentence. ".repeat(14).trim()}`;
    engine.seed(
      "chat-long",
      [
        ["rep", "Give me details"],
        ["atlas", longAnswer],
      ],
      "Long reply",
    );

    const { user } = await openSessionPage(engine);
    await openFromRail("Long reply");
    await waitFor(() => expect(within(sessionLog()).getByText(longAnswer)).toBeVisible());

    const reply = sessionLog().querySelector<HTMLElement>('article[data-role="atlas"]');
    if (!reply) throw new Error("expected reply");

    await user.click(within(reply).getByRole("button", { name: "More actions" }));
    await user.click(await screen.findByRole("menuitem", { name: "Read aloud" }));

    await waitFor(() => expect(played).toHaveLength(1));
    const player = createdAudio.at(-1);
    if (!player) throw new Error("expected audio element");

    act(() => {
      fireEvent.ended(player);
    });
    await waitFor(() => expect(played).toHaveLength(2));

    act(() => {
      fireEvent.ended(player);
    });
    await waitFor(() => expect($readAloud.get()).toEqual({ status: "idle" }));
  });

  it("disables Read aloud with a calm note during a live voice call or dictation", async () => {
    const engine = new FakeEngine();
    engine.seed(
      "chat-busy",
      [
        ["rep", "Hello"],
        ["atlas", "Ready when you are."],
      ],
      "Busy voice",
    );

    const { user } = await openSessionPage(engine);
    await openFromRail("Busy voice");
    await waitFor(() =>
      expect(within(sessionLog()).getByText("Ready when you are.")).toBeVisible(),
    );

    act(() => {
      $voiceCall.set({
        active: {
          callId: "call-1",
          sessionId: "chat-busy",
          teammateId: null,
          agentName: "Atlas",
          avatarColor: null,
          phase: "listening",
          muted: false,
          startedAt: Date.now(),
          elapsedSeconds: 5,
          voice: "",
          speed: 1,
          language: "auto",
          ttsBackend: "",
          inputLevel: 0,
          outputLevel: 0,
          workSummary: null,
          error: null,
        },
        receipts: {},
      });
    });

    const reply = sessionLog().querySelector<HTMLElement>('article[data-role="atlas"]');
    if (!reply) throw new Error("expected reply");

    await user.click(within(reply).getByRole("button", { name: "More actions" }));
    const item = await screen.findByRole("menuitem", { name: "Read aloud" });
    expect(item).toHaveAttribute("aria-disabled", "true");
    expect(screen.getByText("Can't read aloud during a call or dictation")).toBeVisible();
    await user.keyboard("{Escape}");

    // Ending the voice call but starting dictation keeps it disabled.
    act(() => {
      resetVoiceCallStore();
      $dictationActive.set(1);
    });
    await user.click(within(reply).getByRole("button", { name: "More actions" }));
    expect(await screen.findByRole("menuitem", { name: "Read aloud" })).toHaveAttribute(
      "aria-disabled",
      "true",
    );
    expect(screen.getByText("Can't read aloud during a call or dictation")).toBeVisible();
  });

  it("fails calmly when TTS is unavailable", async () => {
    const engine = new FakeEngine();
    engine.readAloudRefusal = "Voice isn't available right now.";
    engine.seed(
      "chat-err",
      [
        ["rep", "Hello"],
        ["atlas", "Try reading this."],
      ],
      "TTS failure",
    );

    const { user } = await openSessionPage(engine);
    await openFromRail("TTS failure");
    await waitFor(() => expect(within(sessionLog()).getByText("Try reading this.")).toBeVisible());

    const reply = sessionLog().querySelector<HTMLElement>('article[data-role="atlas"]');
    if (!reply) throw new Error("expected reply");

    await user.click(within(reply).getByRole("button", { name: "More actions" }));
    await user.click(await screen.findByRole("menuitem", { name: "Read aloud" }));

    expect(await screen.findByText(/Voice isn't available right now\./)).toBeVisible();
    expect($readAloud.get()).toEqual({ status: "idle" });
    expect(played).toEqual([]);
  });
});
