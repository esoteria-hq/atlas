// A fake of the user's calendar behind the sources; every window read and every change is recorded.
import type { MeetingView, MeetingVisualImage } from "../../src/renderer/api/meeting";
import type { CalendarMeeting, MeetingsApi } from "../../src/renderer/api/meetings";

export class FakeMeetings {
  /** Every window asked for, as [from, to]. */
  readonly reads: [number, number][] = [];
  /** Every change made on a meeting, in order. */
  readonly calls: string[] = [];
  /** What each meeting's page adds to its calendar row. */
  readonly pages = new Map<string, Omit<MeetingView, "meeting">>();
  /** Shared-screen visual images keyed by `${recordingId}:${tag}`. */
  readonly visuals = new Map<string, MeetingVisualImage>();
  calendar: "connected" | "off" = "connected";
  /** True: this Atlas can't read a calendar. */
  unreadable = false;
  /** True makes every read fail, as when Atlas can't be reached. */
  failing = false;
  private gate: Promise<void> | null = null;
  private open: (() => void) | null = null;

  constructor(public meetings: CalendarMeeting[]) {}

  hold(): () => void {
    this.gate = new Promise<void>((done) => {
      this.open = done;
    });
    return () => {
      this.gate = null;
      this.open?.();
    };
  }

  get sources(): Partial<MeetingsApi> {
    const note = (call: string) => {
      this.calls.push(call);
    };
    return {
      meetings: async (from, to) => {
        this.reads.push([from, to]);
        if (this.gate) await this.gate;
        if (this.failing) throw new Error("Atlas can't be reached");
        if (this.unreadable) return null;
        const meetings = this.meetings.filter(
          (m) => Date.parse(m.end) > from && Date.parse(m.start) < to,
        );
        return { meetings, calendar: this.calendar };
      },
      meeting: async (id) => {
        const meeting = this.meetings.find((m) => m.id === id);
        return meeting ? { record: null, ...this.pages.get(id), meeting } : null;
      },
      renameMeeting: async (recordId, name) => {
        note(`rename ${recordId} ${name}`);
        for (const [id, page] of this.pages) {
          if (page.record?.id === recordId)
            this.pages.set(id, { ...page, record: { ...page.record, title: name } });
        }
        return null;
      },
      renameSpeaker: async (recordId, from, to) => note(`speaker ${recordId} ${from} ${to}`),
      rewriteWriteUp: async (recordId) => note(`rewrite ${recordId}`),
      undoRewrite: async (recordId) => note(`undo rewrite ${recordId}`),
      tellAtlas: async (recordId, commitment, answer) => {
        note(`tell ${recordId} ${commitment} ${answer}`);
        return "filed";
      },
      rateWriteUp: async (recordId, verdict, words) =>
        note(`verdict ${recordId} ${verdict}${words ? ` ${words}` : ""}`),
      recordingVisual: async (recordingId, tag) => {
        note(`visual ${recordingId} ${tag}`);
        const visual = this.visuals.get(`${recordingId}:${tag}`);
        if (!visual) throw new Error("Visual not found.");
        return visual;
      },
    };
  }
}
