// The desktop's timings for the Trace of the run each belongs to (`desktop.beats`): sent in order,
// held while the engine is out of reach and sent once it is back; past `holds` the oldest go.
import {
  type DesktopBeat,
  type DesktopBeatKind,
  MAX_DETAIL,
  MAX_ERROR_DETAIL,
  RPC_ERROR_CODES,
} from "../contract/generated";
import { type SocketConnectionState, EngineError } from "../shared/engine-client";
import { tallySpeech } from "./speech-counts";

export interface BeatLine {
  readonly state: SocketConnectionState;
  once(method: "desktop.beats", params: { beats: DesktopBeat[] }): Promise<unknown>;
  onState(listener: (state: SocketConnectionState) => void): () => void;
}

/** Default window over which individual beats coalesce into one `desktop.beats` RPC. */
export const BEAT_BATCH_MS = 2_000;

export interface BeatOptions {
  now: () => number;
  holds: number;
  /** Coalesce beats for this many ms before sending (0 sends immediately). */
  batchMs: number;
  /**
   * The speech count on this computer: every beat is counted here first, reached the engine or not.
   */
  tally: (kind: string, detail: string, atMs: number) => void;
}

/** What the desktop's timings are said through: a kind, its session once known, a short word. */
export type Beat = (
  kind: DesktopBeatKind,
  sessionId: string | null,
  detail?: string,
  at?: number,
) => void;

/** Each error `log` writes, already scrubbed, as a beat of the chat `chatOf` names for the page
 * that logged it (null for main's own): the main window's open chat for its own errors, so they
 * join that chat's run in its Trace, and none for any other, which shows only in the timeline. */
export function beatErrors<Page>(
  log: { onError(listener: (text: string, from: Page | null) => void): () => void },
  beat: Beat,
  chatOf: (from: Page | null) => string | null,
): () => void {
  return log.onError((text, from) => beat("desktop.error", chatOf(from), text));
}

export class Beats {
  private readonly waiting: DesktopBeat[] = [];
  private sending = false;
  private unanswered: DesktopBeat[] | null = null;
  private batchTimer: ReturnType<typeof setTimeout> | undefined;
  private readonly options: BeatOptions;

  constructor(
    private readonly line: BeatLine,
    options: Partial<BeatOptions> = {},
  ) {
    this.options = {
      now: Date.now,
      holds: 500,
      batchMs: BEAT_BATCH_MS,
      tally: tallySpeech,
      ...options,
    };
    line.onState((state) => {
      if (state === "open") this.flush();
    });
  }

  /** A timing, now unless `at` (milliseconds) says when. */
  readonly beat: Beat = (kind, sessionId, detail = "", at) => {
    const atMs = at ?? this.options.now();
    this.options.tally(kind, detail, atMs);
    this.waiting.push({
      kind,
      at: atMs / 1000,
      session_id: sessionId,
      detail: detail.slice(0, kind === "desktop.error" ? MAX_ERROR_DETAIL : MAX_DETAIL),
    });
    this.waiting.splice(0, Math.max(0, this.waiting.length - this.options.holds));
    if (this.options.batchMs <= 0 || this.waiting.length >= this.options.holds) {
      this.flush();
    } else if (!this.batchTimer && this.line.state === "open") {
      this.batchTimer = setTimeout(() => {
        this.batchTimer = undefined;
        void this.send();
      }, this.options.batchMs);
    }
  };

  /** Sends any queued beats immediately and cancels any pending batch timer. */
  flush(): void {
    clearTimeout(this.batchTimer);
    this.batchTimer = undefined;
    void this.send();
  }

  private async send(): Promise<void> {
    if (this.sending || this.line.state !== "open" || this.waiting.length === 0) return;
    this.sending = true;
    // A batch whose answer was lost goes again as it was, under its key, so the engine keeps
    // none of it twice; what came after it goes next.
    const batch = this.unanswered ?? this.waiting.slice();
    let again = false;
    try {
      await this.line.once("desktop.beats", { beats: batch });
      this.unanswered = null;
      this.drop(batch);
      again = this.waiting.length > 0;
    } catch (error) {
      // The engine answered no: these can never be kept, so they go, unless it is an engine
      // that keeps less of an error, which is sent them again once cut. Out of reach: they wait,
      // in order, for the engine to be back.
      const answered = error instanceof EngineError && error.code !== null;
      this.unanswered = answered ? null : batch;
      if (answered && error.code === RPC_ERROR_CODES.INVALID_PARAMS && this.cutErrors(batch))
        again = true;
      else if (answered) this.drop(batch);
    } finally {
      this.sending = false;
    }
    if (again) void this.send();
  }

  private cutErrors(batch: DesktopBeat[]): boolean {
    const long = new Set(batch.filter((beat) => beat.detail.length > MAX_DETAIL));
    if (long.size === 0) return false;
    for (const [at, beat] of this.waiting.entries())
      if (long.has(beat)) this.waiting[at] = { ...beat, detail: beat.detail.slice(0, MAX_DETAIL) };
    return true;
  }

  private drop(batch: DesktopBeat[]): void {
    const sent = new Set(batch);
    const left = this.waiting.filter((beat) => !sent.has(beat));
    this.waiting.splice(0, this.waiting.length, ...left);
  }
}
