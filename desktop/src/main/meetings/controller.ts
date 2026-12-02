// Recording consent, calendar reminders and in-call offers share one decision and one active take.
// The capsule closes once the rep answers; a live take shows in the menu bar (`tray.ts`), the
// capsule comes back every two hours to ask whether the meeting goes on, and the rep hears of
// every way a take ends (old Atlas meeting-detector.ts, menubar.ts, long-take-watch.ts).
import type { Meeting, MeetingCaptureState } from "../../contract/generated";
import type { CapsuleView, CueKind, OfferedMeeting } from "../../preload/bridge";
import { nameOfAddress } from "../../shared/address-name";
import { recordingFrom } from "../../shared/meeting-words";
import { type CaptureWarning, MicrophoneBlocked } from "./capture";
import { RecorderStopUnconfirmed } from "./stop-recorder";
import { callApp, callTitle } from "./detection-apps";

export interface MeetingTake {
  stop(reason?: "schedule" | "quit" | "external"): Promise<"saved" | "interrupted" | "forced">;
  ended: Promise<void>;
  /** What the recorder warns of while it records. */
  onWarning?(listener: (warning: CaptureWarning) => void): void;
}
export interface MeetingPorts {
  now(): number;
  idle(): boolean;
  show(view: CapsuleView): void;
  /** The view the capsule comes back to until it is answered (the check-in); null lets it close. */
  rest(view: CapsuleView | null): void;
  cue(kind: CueKind): void;
  /** Whether the microphone may be used, asking the system's prompt first if it never was. */
  microphone(): Promise<boolean>;
  /** Opens where the microphone is allowed (System Settings' Microphone page on a Mac). */
  micSettings(): void;
  changed(state: MeetingCaptureState): void;
  open(url: string): Promise<void>;
  capture(meeting: Meeting | null): Promise<MeetingTake>;
  decided(key: string): boolean;
  decide(key: string, until: number): void;
  /** The rep's own calendar addresses, left out of who an offer says is on a meeting. */
  repAddresses(): readonly string[];
  /** Opens the main window on this meeting's brief. */
  openBrief(meetingId: string): void;
}
export interface CallEvidence {
  known?: boolean;
  complete?: boolean;
}
interface Offer {
  meeting: Meeting | null;
  key: string;
  detected: string | null;
  expires: number;
  scheduled: boolean;
}
/** Every two hours of a take the rep is asked whether the meeting goes on (old Atlas's long-take
 * watch, its ADR-732: a recording is bounded by a question, not a timer). */
const CHECK_IN_MS = 2 * 60 * 60_000;
/** An unanswered check-in stops the recording after this long: silence is an answer. */
const ANSWER_MS = 60_000;
/** An unanswered offer settles as Not now after this long. */
const OFFER_MS = 60_000;
const TRANSCRIPT = "The transcript will appear on the meeting.";
const STOPPED = `Stopped recording. ${TRANSCRIPT}`;
const MEETING_ENDED = `Your meeting ended, so Atlas stopped recording. ${TRANSCRIPT}`;
const NOT_SAVED = "This recording couldn't be saved: the recorder caught no audio.";

/** What the rep hears of a take's trouble: the capsule's line (Atlas shows no system
 * notifications: the user, 2026-10-26). */
interface Told {
  line: string;
}
const TOLD = {
  micSilent: {
    line: "Atlas can't hear your microphone. The other side of the call is still recorded.",
  },
  callQuiet: {
    line: "Atlas stopped hearing the call. Stop the recording and start a new one to keep going.",
  },
  unanswered: { line: `No answer, so Atlas stopped recording. ${TRANSCRIPT}` },
  stopped: { line: "Your recording stopped. What it caught is saved." },
  forcing: {
    line: "The recorder isn't responding. Atlas is forcing it to stop and checking the saved audio.",
  },
  forced: { line: "The recorder had to be stopped forcibly. What it caught is saved." },
  stoppedEmpty: { line: "Your recording stopped before it could save anything." },
} satisfies Record<string, Told>;

/** A recording of `title` that couldn't be kept. */
const lost = (title: string): Told => ({
  line: `Your recording of "${title}" couldn't be saved: the recorder caught no audio. Write down what mattered while it's fresh.`,
});

function roomKey(link: string | null | undefined): string | null {
  if (!link) return null;
  try {
    const url = new URL(link);
    if (url.hostname === "zoom.us" || url.hostname.endsWith(".zoom.us")) {
      const id = /\/(?:j|wc(?:\/join)?)\/(\d+)/.exec(url.pathname);
      if (id) return `zoom:${id[1]}`;
    }
    return `${url.hostname}${decodeURIComponent(url.pathname).replace(/\/+$/, "")}`;
  } catch {
    return null;
  }
}

export class MeetingController {
  state: MeetingCaptureState = { state: "idle", pending_uploads: 0 };
  offer: Offer | null = null;
  private take: MeetingTake | null = null;
  private beginning: Promise<MeetingTake> | null = null;
  private ending: Promise<void> | null = null;
  private endAt = Infinity;
  private detected: string | null = null;
  private callKey: string | null = null;
  private missing = 0;
  private candidate: string | null = null;
  private confirmations = 0;
  private blind = 0;
  private roomChanges = 0;
  private takeCall: string | null = null;
  private quietAt: number | null = null;
  private startedAt = 0;
  /** When the next "Still in the meeting?" is asked. */
  private askAt = Infinity;
  /** When an unanswered check-in stops the take; Infinity while none is asked. */
  private answerBy = Infinity;
  /** The take stopped because its check-in went unanswered. */
  private unanswered = false;
  /** The recorder ended the take itself, not the rep or Atlas. */
  private unexpected = false;
  /** Meetings whose two-minute reminder ran out unanswered: asked once more as they start (live
   * 2026-10-20 a rep away for that minute got no second chance, live-test-fixes 25). */
  private askAgain = new Map<string, Meeting>();
  /** Meetings asked again already: their second reminder running out is Not now. */
  private askedAgain = new Set<string>();
  private readonly listeners = new Set<() => void>();
  constructor(private readonly ports: MeetingPorts) {}
  refresh(): void {
    this.update({});
  }
  subscribe(listener: () => void): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  tick(meetings: readonly Meeting[], detected: string | null, evidence: CallEvidence = {}): void {
    const now = this.ports.now();
    if (this.offer && now >= this.offer.expires) this.lapse();
    this.blind = evidence.known === false ? this.blind + 1 : 0;
    if (evidence.known === false && this.blind <= 60) {
      this.checkLimits(now);
      return;
    }
    if (evidence.known === false) detected = null;
    const confirmed = this.observe(detected);
    if (this.state.state === "recording") {
      this.watchRecording(now, detected, confirmed, evidence);
      return;
    }
    if (this.offer) {
      if (!detected && this.offer.detected) this.withdraw();
      else if (now >= this.offer.expires) this.lapse();
      return;
    }
    if (this.state.state !== "idle" || !this.ports.idle()) return;
    const room = detected?.includes("|")
      ? roomKey(detected.slice(detected.indexOf("|") + 1))
      : null;
    const eligible = meetings.filter(
      (m) =>
        !m.all_day &&
        !m.declined &&
        Date.parse(m.end) > now &&
        (!room || roomKey(m.join_url) === room) &&
        // A reminder that ran out waits for the meeting's start (`dueAgain`).
        (!!detected || !this.askAgain.has(`event:${m.id}`)),
    );
    const matching = room
      ? [...eligible].sort(
          (a, b) => Math.abs(Date.parse(a.start) - now) - Math.abs(Date.parse(b.start) - now),
        )[0]
      : null;
    const again = detected ? null : this.dueAgain(meetings, now);
    const meeting =
      again ??
      matching ??
      (detected ? eligible.find((m) => Date.parse(m.start) <= now) : null) ??
      eligible.find((m) => Date.parse(m.start) - now <= 120_000 && Date.parse(m.start) >= now);
    const scheduled = !!meeting && !detected && !!meeting.join_url;
    if (detected && !confirmed) return;
    if (!meeting && !confirmed) return;
    if (meeting && !detected && !meeting.join_url) return;
    const key = meeting ? `event:${meeting.id}` : (this.callKey ?? "");
    if (this.ports.decided(key)) {
      if (this.callKey) this.ports.decide(this.callKey, now + 4 * 60 * 60_000);
      return;
    }
    if (this.callKey && this.ports.decided(this.callKey)) return;
    this.offer = {
      meeting: meeting ?? null,
      key,
      detected: this.callKey,
      expires: now + OFFER_MS,
      scheduled,
    };
    this.ports.show({
      kind: "meeting-offer",
      title: meeting?.title || callTitle(this.candidate ?? this.detected ?? ""),
      scheduled,
      closesAt: now + OFFER_MS,
      waitMs: OFFER_MS,
      meeting: meeting ? this.offered(meeting) : null,
    });
  }

  /** An offer nobody answered: a scheduled meeting's first reminder is asked once more at its
   * start; any other is Not now. */
  private lapse(): void {
    const offer = this.offer;
    if (!offer?.scheduled || !offer.meeting || this.askedAgain.has(offer.key))
      return this.dismiss();
    this.askAgain.set(offer.key, offer.meeting);
    this.withdraw();
  }

  /** A meeting asked again now: still on the calendar, and started at most five minutes ago. */
  private dueAgain(meetings: readonly Meeting[], now: number): Meeting | null {
    for (const [key, asked] of this.askAgain) {
      const meeting = meetings.find((m) => m.id === asked.id && !m.declined);
      const start = Date.parse((meeting ?? asked).start);
      if (meeting && now < start) continue;
      this.askAgain.delete(key);
      if (!meeting || now - start > 5 * 60_000) continue;
      this.askedAgain.add(key);
      return meeting;
    }
    return null;
  }

  /** Open brief on the offer: the offered meeting's brief, once it is ready; the offer stays. */
  openBrief(): void {
    const meeting = this.offer?.meeting;
    if (meeting?.brief_id && meeting.brief_state === "ready") this.ports.openBrief(meeting.id);
  }

  dismiss(hide = true): void {
    const offer = this.offer;
    if (!offer) return;
    this.remember(offer);
    this.offer = null;
    if (hide) this.ports.show({ kind: "hidden" });
  }

  async answer(yes: boolean): Promise<void> {
    const offer = this.offer;
    if (!offer || this.ports.now() >= offer.expires) {
      this.dismiss();
      return;
    }
    this.dismiss();
    if (!yes) return;
    if (offer.scheduled && offer.meeting?.join_url) {
      try {
        await this.ports.open(offer.meeting.join_url);
      } catch {
        this.update({ state: "idle", problem: "Atlas couldn't open the meeting link." });
        return;
      }
    }
    await this.start(offer.meeting);
  }

  async start(meeting: Meeting | null): Promise<void> {
    if (this.state.state !== "idle")
      throw new Error("Atlas is already recording or saving a meeting.");
    this.dismiss();
    if (meeting)
      this.ports.decide(
        `event:${meeting.id}`,
        Math.max(Date.parse(meeting.end) + 60_000, this.ports.now() + 60_000),
      );
    if (this.callKey) this.ports.decide(this.callKey, this.ports.now() + 4 * 60 * 60_000);
    this.update({
      state: "starting",
      meeting_id: meeting?.id ?? null,
      title: meeting?.title || callTitle(this.candidate ?? this.detected ?? ""),
      problem: null,
      needs_mic: false,
    });
    try {
      if (!(await this.ports.microphone())) throw new MicrophoneBlocked();
      this.beginning = this.ports.capture(meeting);
      const take = await this.beginning;
      this.take = take;
      const now = this.ports.now();
      this.endAt = meeting && Date.parse(meeting.end) > now ? Date.parse(meeting.end) : Infinity;
      this.quietAt = null;
      this.takeCall = this.confirmations >= 2 ? this.candidate : null;
      this.roomChanges = 0;
      this.startedAt = now;
      this.askAt = now + CHECK_IN_MS;
      this.answerBy = Infinity;
      this.unanswered = false;
      this.unexpected = false;
      this.update({ state: "recording", started_at: new Date(now).toISOString() });
      this.say(recordingFrom(process.platform));
      take.onWarning?.((warning) => this.warned(warning));
      const ended = () => {
        if (this.take !== take) return;
        this.unexpected = true;
        void this.stop("external");
      };
      void take.ended.then(ended, ended);
    } catch (error) {
      const problem = error instanceof Error ? error.message : "Atlas couldn't start recording.";
      // However it was started (the Calendar, the tray, an offer), a blocked microphone opens the
      // page that allows it; the Record key offers it again.
      const needsMic = error instanceof MicrophoneBlocked;
      this.update({ state: "idle", problem, needs_mic: needsMic });
      if (needsMic) this.ports.micSettings();
      this.ports.show({ kind: "notice", text: problem });
      this.ports.cue("error");
      throw error;
    } finally {
      this.beginning = null;
    }
  }

  /** Keep recording: the rep's answer to "Still in the meeting?", asked again in two hours. */
  keep(): void {
    if (this.state.state !== "recording" || this.answerBy === Infinity) return;
    this.answerBy = Infinity;
    this.askAt = this.ports.now() + CHECK_IN_MS;
    this.ports.rest(null);
  }

  stop(reason?: "schedule" | "quit" | "external"): Promise<void> {
    if (this.beginning)
      return this.beginning.then(
        () => this.stop(reason),
        () => undefined,
      );
    if (this.ending) return this.ending;
    const take = this.take;
    if (!take) return Promise.resolve();
    this.take = null;
    const title = this.state.title || "Meeting";
    const unexpected = this.unexpected;
    this.answerBy = Infinity;
    this.ports.rest(null);
    this.update({ state: "saving" });
    if (this.unanswered) this.tell(TOLD.unanswered);
    else if (!unexpected && reason !== "quit")
      this.say(reason === "schedule" ? MEETING_ENDED : STOPPED);
    if (!unexpected && reason !== "quit") this.ports.cue("recording-stopped");
    this.ending = take
      .stop(reason)
      .then(
        (outcome) => {
          if (outcome === "forced") this.tell(TOLD.forced);
          else if (unexpected || outcome === "interrupted") this.tell(TOLD.stopped);
          this.update({ state: "idle" });
        },
        (error: unknown) => {
          if (error instanceof RecorderStopUnconfirmed) {
            this.say(error.message);
            this.update({ state: "idle", problem: error.message });
          } else {
            this.tell(unexpected ? TOLD.stoppedEmpty : lost(title));
            this.update({ state: "idle", problem: NOT_SAVED });
          }
        },
      )
      .finally(() => {
        this.ending = null;
      });
    return this.ending;
  }

  /** What the recorder warned of, told to the rep: their side unheard, or the call gone quiet. */
  private warned(warning: CaptureWarning): void {
    if (warning === "stop_forced") {
      if (this.state.state === "saving") this.tell(TOLD.forcing);
      return;
    }
    if (this.state.state !== "recording") return;
    this.tell(warning === "mic_silent" ? TOLD.micSilent : TOLD.callQuiet);
  }

  private tell(told: Told): void {
    this.say(told.line);
  }

  /** A notice, when the capsule is free to show one. */
  private say(text: string): void {
    if (this.ports.idle()) this.ports.show({ kind: "notice", text });
  }

  private watchRecording(
    now: number,
    detected: string | null,
    confirmed: boolean,
    evidence: CallEvidence,
  ): void {
    this.checkLimits(now);
    if (this.state.state !== "recording") return;
    if (detected && this.takeCall && detected !== this.takeCall) {
      this.roomChanges++;
      if (this.roomChanges >= (evidence.complete ? 3 : 24)) {
        void this.stop();
        this.detected = null;
        this.callKey = null;
        return;
      }
    } else this.roomChanges = 0;
    if (!this.takeCall && confirmed) {
      this.takeCall = detected;
      this.detected = detected;
      this.callKey ??= `call:${detected}:${now}`;
      this.ports.decide(this.callKey, now + 4 * 60 * 60_000);
    }
    if (detected) this.quietAt = null;
    else if (this.endAt === Infinity && this.takeCall) {
      this.quietAt ??= now;
      if (now - this.quietAt >= 60_000) void this.stop();
    }
  }
  private observe(signal: string | null): boolean {
    if (!signal) {
      this.confirmations = 0;
      this.candidate = null;
      if (++this.missing >= 12) {
        this.detected = null;
        this.callKey = null;
      }
      return false;
    }
    this.missing = 0;
    this.confirmations = this.candidate === signal ? this.confirmations + 1 : 1;
    this.candidate = signal;
    if (this.confirmations < 2) return false;
    if (signal !== this.detected && this.state.state !== "recording") {
      this.callKey = `call:${signal}:${this.ports.now()}`;
      this.detected = signal;
    }
    return true;
  }
  private checkLimits(now: number): void {
    if (this.state.state !== "recording") return;
    if (now >= this.endAt) void this.stop("schedule");
    else if (this.answerBy !== Infinity && !this.ports.idle()) {
      // The check-in waits under something the rep is doing: its minute starts once it shows.
      this.answerBy = now + ANSWER_MS;
      this.ports.rest(this.checkIn());
    } else if (now >= this.answerBy) {
      this.unanswered = true;
      void this.stop("external");
    } else if (now >= this.askAt) {
      this.askAt = Infinity;
      this.answerBy = now + ANSWER_MS;
      // Resting, it comes back after anything shown over it until the rep answers.
      this.ports.rest(this.checkIn());
    }
  }
  private checkIn(): CapsuleView {
    return {
      kind: "meeting-check-in",
      title: this.state.title || "Meeting",
      startedAt: this.startedAt,
      stopsAt: this.answerBy,
      waitMs: ANSWER_MS,
    };
  }
  private offered(meeting: Meeting): OfferedMeeting {
    const rep = new Set(this.ports.repAddresses().map((address) => address.toLowerCase()));
    return {
      start: meeting.start,
      end: meeting.end,
      app: meeting.join_url ? callApp(meeting.join_url) : null,
      people: meeting.attendees
        .filter((attendee) => !rep.has(attendee.toLowerCase()))
        .map(nameOfAddress),
      briefReady: !!meeting.brief_id && meeting.brief_state === "ready",
    };
  }
  private withdraw(): void {
    this.offer = null;
    this.ports.show({ kind: "hidden" });
  }
  private remember(offer: Offer): void {
    const until = offer.meeting
      ? Date.parse(offer.meeting.end) + 60_000
      : this.ports.now() + 4 * 60 * 60_000;
    this.ports.decide(offer.key, until);
    if (offer.detected) this.ports.decide(offer.detected, until);
  }
  private update(change: Partial<MeetingCaptureState>): void {
    this.state = { ...this.state, ...change };
    this.ports.changed(this.state);
    for (const listener of this.listeners) listener();
  }
}
