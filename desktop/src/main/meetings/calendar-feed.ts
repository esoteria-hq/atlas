// Calendar refresh runs independently of call detection and discards results from another profile.
import type { CalendarListParams, CalendarListResult, Meeting } from "../../contract/generated";
import type { Connection } from "../connection";
/** Fallback refresh interval when no `pages.changed` ("calendar") event has arrived. */
export const CALENDAR_FALLBACK_MS = 5 * 60_000;

export class MeetingCalendar {
  private owner: Connection | null = null;
  private generation = 0;
  private pending: number | null = null;
  private nextRead = 0;
  private cached: Meeting[] = [];
  private addresses: string[] = [];
  private closed = false;
  constructor(
    private readonly request: (params: CalendarListParams) => Promise<CalendarListResult>,
    private readonly connection: () => Connection | null,
  ) {}
  meetings(now: number): Meeting[] {
    if (this.closed) return [];
    const owner = this.connection();
    if (owner?.serverUrl !== this.owner?.serverUrl || owner?.token !== this.owner?.token) {
      this.owner = owner;
      this.generation++;
      this.pending = null;
      this.nextRead = 0;
      this.cached = [];
      this.addresses = [];
    }
    if (owner && this.pending === null && now >= this.nextRead) this.refresh(now);
    return this.cached;
  }
  /** The user's own addresses on their connected calendar accounts, as last read. */
  repAddresses(): readonly string[] {
    return this.addresses;
  }
  /** Marks the cached calendar stale so the next poll refreshes immediately. */
  invalidate(): void {
    this.nextRead = 0;
  }
  close(): void {
    this.closed = true;
    this.cached = [];
    this.addresses = [];
  }
  private refresh(now: number): void {
    const generation = this.generation;
    this.pending = generation;
    this.nextRead = now + CALENDAR_FALLBACK_MS;
    const start = new Date(now);
    start.setHours(0, 0, 0, 0);
    const end = new Date(start);
    end.setDate(end.getDate() + 2);
    void this.request({ start: start.toISOString(), end: end.toISOString() })
      .then(
        (result) => {
          if (this.closed || generation !== this.generation) return;
          this.cached = result.meetings;
          this.addresses = result.accounts.map((account) => account.address);
        },
        () => undefined,
      )
      .finally(() => {
        if (this.pending === generation) this.pending = null;
      });
  }
}
