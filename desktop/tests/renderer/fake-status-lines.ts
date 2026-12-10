import type { EventPayloads } from "../../src/contract/generated";
import type { FakeRun } from "./fake-run";

export interface FakeSessionRecord<TSocket, TEvent> {
  seq: number;
  run: FakeRun | null;
  sockets: Set<TSocket>;
  /** The latest events, kept for `session.events.since`. */
  recent: TEvent[];
  /** Every event numbered up to here may be gone from `recent`. */
  droppedThrough: number;
}

export function createSessionRecord<TSocket, TEvent>(): FakeSessionRecord<TSocket, TEvent> {
  return { seq: 0, run: null, sockets: new Set(), recent: [], droppedThrough: 0 };
}

export interface SessionStatusState {
  line: string | null;
  onCloudComputer: boolean;
}

type PublishStatus = <E extends "status_line.set" | "status_line.cleared">(
  sessionId: string,
  event: E,
  payload: EventPayloads[E],
) => void;

/** Session-level live status line store for FakeEngine (streaming runs and background work). */
export class FakeStatusLines {
  private readonly states = new Map<string, SessionStatusState>();

  constructor(private readonly publish: PublishStatus) {}

  resumeFields(sessionId: string, run: FakeRun | null) {
    const state = this.states.get(sessionId);
    return {
      status_line: state?.line ?? run?.statusLine ?? null,
      on_cloud_computer: Boolean(state?.onCloudComputer || run?.onCloudComputer),
    };
  }

  set(sessionId: string, text: string | null, onCloudComputer = false): void {
    const next: SessionStatusState = {
      line: text,
      onCloudComputer: text !== null && onCloudComputer,
    };
    this.states.set(sessionId, next);
    if (text === null) this.publish(sessionId, "status_line.cleared", {});
    else
      this.publish(sessionId, "status_line.set", {
        text,
        on_cloud_computer: next.onCloudComputer,
      });
  }

  clear(): void {
    this.states.clear();
  }
}
