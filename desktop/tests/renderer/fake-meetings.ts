// A fake of the rep's calendar behind the sources: the meetings in each window asked for, whether a
// calendar is connected, or no calendar to read at all; each meeting's page (what its invite says
// and its recording); and every change made on one. Every window read and every change is recorded,
// and a renamed recording keeps its new name.
import type { MeetingView } from "../../src/renderer/api/meeting";
import type { Meeting } from "../../src/renderer/api/meetings";
import type { AtlasSources } from "../../src/renderer/api/sources";

export class FakeMeetings {
  /** Every window asked for, as [from, to]. */
  readonly reads: [number, number][] = [];
  /** Every change made on a meeting, in order. */
  readonly calls: string[] = [];
  /** What each meeting's page adds to its calendar row. */
  readonly pages = new Map<string, Omit<MeetingView, "meeting">>();
  calendar: "connected" | "off" = "connected";
  /** True: this Atlas can't read a calendar. */
  unreadable = false;
  /** True makes every read fail, as when Atlas can't be reached. */
  failing = false;
  /** A read held while set, as a calendar slow to answer; `hold()` holds them, `release()` lets
   * them go. */
  private gate: Promise<void> | null = null;
  private open: (() => void) | null = null;

  constructor(public meetings: Meeting[]) {}

  hold(): () => void {
    this.gate = new Promise<void>((done) => {
      this.open = done;
    });
    return () => {
      this.gate = null;
      this.open?.();
    };
  }

  get sources(): Partial<AtlasSources> {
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
    };
  }
}
