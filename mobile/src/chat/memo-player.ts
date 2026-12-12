import type {
  VoiceMemoAudioResult,
  VoiceMemoSegmentsResult,
} from "../../../desktop/src/contract/generated";
import type { AudioStatus } from "expo-audio";

export type Tick = Pick<
  AudioStatus,
  "currentTime" | "duration" | "playing" | "didJustFinish" | "error"
>;
export type Clip = {
  listen: (callback: (status: Tick) => void) => void;
  play: () => void;
  pause: () => void;
  seek: (seconds: number) => Promise<void>;
  dispose: () => void;
};
type Source = {
  segments: () => Promise<VoiceMemoSegmentsResult>;
  audio: (segment: number) => Promise<VoiceMemoAudioResult>;
  clip: (data: VoiceMemoAudioResult) => Clip;
};
export type MemoState = {
  phase: "idle" | "preparing" | "playing" | "paused";
  segment: number;
  count: number;
  truncated: boolean;
  position: number;
  duration: number;
  problem?: string;
};
export const initialMemo: MemoState = {
  phase: "idle",
  segment: 0,
  count: 0,
  truncated: false,
  position: 0,
  duration: 0,
};
let owner: (() => void) | undefined;
export function stopMemo() {
  owner?.();
}

export function memoPlayer(source: Source, notify: (state: MemoState) => void) {
  let state = initialMemo;
  let player: Clip | undefined;
  let revision = 0;
  const set = (change: Partial<MemoState>) => {
    state = { ...state, ...change };
    notify(state);
  };
  const release = () => {
    revision++;
    const previous = player;
    player = undefined;
    try {
      previous?.dispose();
    } catch {
      // The OS may have released the player already on suspension.
    }
  };
  const stop = (problem?: string) => {
    if (owner === stop) owner = undefined;
    release();
    set({ ...initialMemo, truncated: state.truncated, problem });
  };
  const failed = () =>
    stop("Atlas couldn’t play this audio. Try again or read the transcript.");
  const start = async (segment: number) => {
    release();
    const ticket = revision;
    set({
      phase: "preparing",
      segment,
      position: 0,
      duration: 0,
      problem: undefined,
    });
    try {
      if (!segment) {
        const read = await source.segments();
        if (ticket !== revision) return;
        if (!read.segments.length)
          return stop("There’s no audio for this memo.");
        set({ count: read.segments.length, truncated: read.truncated });
      }
      const audio = await source.audio(segment);
      if (ticket !== revision) return;
      if (audio.media_type !== "audio/mpeg" || !audio.data) return failed();
      player = source.clip(audio);
      player.listen((tick) => {
        if (ticket !== revision) return;
        if (tick.error) return failed();
        if (tick.didJustFinish) {
          if (segment + 1 < state.count) void start(segment + 1);
          else stop();
          return;
        }
        const phase = tick.playing
          ? "playing"
          : state.phase === "preparing"
            ? "preparing"
            : "paused";
        set({ phase, position: tick.currentTime, duration: tick.duration });
      });
      player.play();
    } catch (error) {
      if (ticket !== revision) return;
      if (player || !(error instanceof Error)) failed();
      else stop(error.message);
    }
  };
  return {
    stop,
    toggle() {
      if (state.phase === "idle") {
        stopMemo();
        owner = stop;
        void start(0);
      } else if (state.phase === "preparing") stop();
      else
        try {
          if (state.phase === "playing") {
            player?.pause();
            set({ phase: "paused" });
          } else {
            player?.play();
            set({ phase: "playing" });
          }
        } catch {
          failed();
        }
    },
    seek(fraction: number) {
      if (!player || state.duration <= 0 || !Number.isFinite(fraction)) return;
      const ticket = revision;
      const seconds = state.duration * Math.max(0, Math.min(fraction, 1));
      void player.seek(seconds).catch(() => {
        if (ticket === revision) failed();
      });
    },
  };
}
