// The desktop's timings for the Trace of the run each belongs to (`desktop.beats`): sent in order
// as they happen, held while the engine is out of reach (old Atlas's lesson: the outage it never
// recorded was the one that mattered) and sent once it is back. At most `holds` wait; past that
// the oldest go. The desktop updates on its own schedule, so an engine from before an error kept
// 4,000 characters is sent a batch it refused again with each error cut to 300.
import { type DesktopBeat, type DesktopBeatKind, RPC_ERROR_CODES } from "../contract/generated";
import { type ConnectionState, EngineError } from "../shared/engine-client";
import { tallySpeech } from "./speech-counts";

/** The engine as the timings reach it: Compose's connection from main. */
export interface BeatLine {
  readonly state: ConnectionState;
  once(method: "desktop.beats", params: { beats: DesktopBeat[] }): Promise<unknown>;
  onState(listener: (state: ConnectionState) => void): () => void;
}

export interface BeatOptions {
  now: () => number;
  holds: number;
  /** The speech count on this computer (FIX-SPEC-QUEUE Q2): every beat is counted here first,
   * whether or not it ever reaches the engine. */
  tally: (kind: string, detail: string, atMs: number) => void;
}

/** What the desktop's timings are said through: a kind, its session once known, a short word. */
export type Beat = (
  kind: DesktopBeatKind,
  sessionId: string | null,
  detail?: string,
  at?: number,
) => void;

/** The most a beat's detail keeps (`atlas.api.contracts.desktop_beats.MAX_DETAIL`), and an
 * error's, enough of its stack to read (`MAX_ERROR_DETAIL`). */
const MAX_DETAIL = 300;
const MAX_ERROR_DETAIL = 4_000;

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
  /** The batch sent last whose answer was lost. */
  private unanswered: DesktopBeat[] | null = null;
  private readonly options: BeatOptions;

  constructor(
    private readonly line: BeatLine,
    options: Partial<BeatOptions> = {},
  ) {
    this.options = { now: Date.now, holds: 500, tally: tallySpeech, ...options };
    line.onState((state) => {
      if (state === "open") void this.send();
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
    void this.send();
  };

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

  /** Cuts each error of `batch` still waiting past `MAX_DETAIL`, where it waits; whether any was.
   * A cut batch holds none longer, so one refused again is dropped. */
  private cutErrors(batch: DesktopBeat[]): boolean {
    const long = new Set(batch.filter((beat) => beat.detail.length > MAX_DETAIL));
    if (long.size === 0) return false;
    for (const [at, beat] of this.waiting.entries())
      if (long.has(beat)) this.waiting[at] = { ...beat, detail: beat.detail.slice(0, MAX_DETAIL) };
    return true;
  }

  /** Take these off what waits; any dropped meanwhile for room are gone already. */
  private drop(batch: DesktopBeat[]): void {
    const sent = new Set(batch);
    const left = this.waiting.filter((beat) => !sent.has(beat));
    this.waiting.splice(0, this.waiting.length, ...left);
  }
}
