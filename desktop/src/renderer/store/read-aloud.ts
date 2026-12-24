// Shared read-aloud audio playback for assistant replies (one reply plays at a time).
import { atom } from "nanostores";
import { RPC_ERROR_CODES } from "../../contract/generated";
import type { EngineClient } from "../../shared/engine-client";
import { EngineError } from "../api";
import { toast } from "../components/toast";
import { $voiceCall } from "./voice-call";

type ReadAloudState =
  | { status: "idle" }
  | { status: "loading"; targetId: string }
  | { status: "playing"; targetId: string };

export const $readAloud = atom<ReadAloudState>({ status: "idle" });

/** Number of active dictation/talk-to-Atlas takes across the window. */
export const $dictationActive = atom(0);

export function beginDictationActivity(): () => void {
  $dictationActive.set($dictationActive.get() + 1);
  let active = true;
  return () => {
    if (!active) return;
    active = false;
    $dictationActive.set(Math.max(0, $dictationActive.get() - 1));
  };
}

function isVoiceBusyNow(): boolean {
  return $voiceCall.get().active !== null || $dictationActive.get() > 0;
}

let generation = 0;
let player: HTMLAudioElement | null = null;
const objectUrls = new Set<string>();

function revokeObjectUrls(): void {
  for (const url of objectUrls) {
    URL.revokeObjectURL(url);
  }
  objectUrls.clear();
}

function decodedBytes(base64: string): Uint8Array<ArrayBuffer> {
  const binary = atob(base64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) {
    bytes[i] = binary.charCodeAt(i);
  }
  return bytes;
}

function ensurePlayer(): HTMLAudioElement {
  if (!player) {
    player = new Audio();
  }
  return player;
}

/** Strips markdown punctuation and link URLs so synthesized speech sounds natural. */
export function plainTextForSpeech(markdown: string): string {
  return markdown
    .replace(/```[^\n]*\n([\s\S]*?)```/g, " $1 ")
    .replace(/~~~[^\n]*\n([\s\S]*?)~~~/g, " $1 ")
    .replace(/!\[([^\]]*)\]\([^)]+\)/g, "$1")
    .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
    .replace(/^#{1,6}\s+/gm, "")
    .replace(/^\s*>\s?/gm, "")
    .replace(/[`*_~]+/g, "")
    .replace(/\s+/g, " ")
    .trim();
}

export function stopReadAloud(): void {
  generation += 1;
  if (player) {
    player.onended = null;
    player.onerror = null;
    player.pause();
    player.removeAttribute("src");
  }
  revokeObjectUrls();
  if ($readAloud.get().status !== "idle") {
    $readAloud.set({ status: "idle" });
  }
}

export function resetReadAloud(): void {
  stopReadAloud();
  player = null;
}

$voiceCall.listen((state) => {
  if (state.active !== null && $readAloud.get().status !== "idle") {
    stopReadAloud();
  }
});

$dictationActive.listen((count) => {
  if (count > 0 && $readAloud.get().status !== "idle") {
    stopReadAloud();
  }
});

interface SegmentAudio {
  url: string;
  totalSegments: number;
}

async function fetchSegment(
  engine: EngineClient,
  text: string,
  segment: number,
  runGen: number,
): Promise<SegmentAudio> {
  const result = await engine.request("voice.read_aloud", { text, segment });
  const blob = new Blob([decodedBytes(result.data)], { type: result.media_type });
  const url = URL.createObjectURL(blob);
  if (runGen !== generation) {
    URL.revokeObjectURL(url);
    throw new Error("cancelled");
  }
  objectUrls.add(url);
  return { url, totalSegments: result.total_segments };
}

export async function startReadAloud(
  engine: EngineClient,
  targetId: string,
  markdownText: string,
): Promise<void> {
  if (isVoiceBusyNow()) {
    toast("Can't read aloud during a call or dictation.");
    return;
  }
  const spokenText = plainTextForSpeech(markdownText);
  if (!spokenText) {
    toast("Nothing to read aloud.");
    return;
  }

  stopReadAloud();
  const runGen = generation;
  $readAloud.set({ status: "loading", targetId });

  const prefetched = new Map<number, Promise<SegmentAudio>>();
  const getSegment = (segment: number) => {
    let pending = prefetched.get(segment);
    if (!pending) {
      pending = fetchSegment(engine, spokenText, segment, runGen);
      prefetched.set(segment, pending);
    }
    return pending;
  };

  const playSegment = async (segment: number): Promise<void> => {
    try {
      const { url, totalSegments } = await getSegment(segment);
      if (runGen !== generation) return;

      const audio = ensurePlayer();
      audio.src = url;
      audio.onended = () => {
        if (runGen !== generation) return;
        const next = segment + 1;
        if (next < totalSegments) {
          void playSegment(next);
        } else {
          stopReadAloud();
        }
      };
      audio.onerror = () => {
        if (runGen !== generation) return;
        stopReadAloud();
        toast("Atlas couldn't play that speech.");
      };

      await audio.play();
      if (runGen !== generation) return;
      $readAloud.set({ status: "playing", targetId });

      if (segment + 1 < totalSegments) {
        void getSegment(segment + 1).catch(() => undefined);
      }
    } catch (error) {
      if (runGen !== generation) return;
      stopReadAloud();
      const message =
        error instanceof EngineError &&
        (error.code === RPC_ERROR_CODES.UNAVAILABLE ||
          error.code === RPC_ERROR_CODES.INVALID_PARAMS) &&
        error.message.trim()
          ? error.message
          : "Atlas couldn't read that aloud.";
      toast(message);
    }
  };

  await playSegment(0);
}
