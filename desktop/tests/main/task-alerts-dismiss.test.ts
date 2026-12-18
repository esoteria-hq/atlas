// Active OS notifications are tracked by delivery id and closed when dismissed across devices.
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { TaskNotification } from "../../src/contract/generated";
import { taskAlerts } from "../../src/main/task-alerts";

interface MockAlert {
  title: string;
  body: string;
  closed: number;
  click: () => void;
  closeEvent: () => void;
}

const native = vi.hoisted(() => ({
  shown: [] as MockAlert[],
}));

vi.mock("electron", () => ({
  Notification: class {
    static isSupported = () => true;
    private listeners = new Map<string, (() => void)[]>();
    private record: MockAlert | null = null;
    constructor(private readonly options: { title: string; body: string }) {}
    on(event: string, listener: () => void) {
      this.listeners.set(event, [...(this.listeners.get(event) ?? []), listener]);
    }
    show() {
      const record: MockAlert = {
        ...this.options,
        closed: 0,
        click: () => this.emit("click"),
        closeEvent: () => this.emit("close"),
      };
      this.record = record;
      native.shown.push(record);
    }
    close() {
      if (this.record) this.record.closed += 1;
      this.emit("close");
    }
    private emit(event: string) {
      for (const listener of [...(this.listeners.get(event) ?? [])]) listener();
    }
  },
}));

const notice = (overrides: Partial<TaskNotification> = {}): TaskNotification => ({
  id: "notice-1",
  task_id: "work-1",
  session_id: "session-1",
  execution_id: "exec-1",
  meeting_id: null,
  document_id: null,
  person_id: null,
  card_id: "card-1",
  kind: "approval",
  heading: "Send renewal terms to Priya",
  created_at: 1,
  ...overrides,
});

function createAlerts() {
  return taskAlerts(mkdtempSync(join(tmpdir(), "atlas-alerts-dismiss-")), () => undefined);
}

describe("taskAlerts.dismiss", () => {
  beforeEach(() => {
    native.shown = [];
  });

  it("closes active notifications matching ids, sessionIds, cardIds, or executionIds", () => {
    const alerts = createAlerts();
    alerts.show(
      notice({
        id: "n-id",
        session_id: "s-id",
        card_id: "c-id",
        execution_id: "e-id",
      }),
    );
    alerts.show(
      notice({
        id: "n-session",
        session_id: "s-shared",
        card_id: "c-other",
        execution_id: "e-other",
      }),
    );
    alerts.show(
      notice({
        id: "n-card",
        session_id: "s-card",
        card_id: "c-shared",
        execution_id: "e-card",
      }),
    );
    alerts.show(
      notice({
        id: "n-exec",
        session_id: "s-exec",
        card_id: null,
        execution_id: "e-shared",
        kind: "question",
      }),
    );
    alerts.show(
      notice({
        id: "n-keep",
        session_id: "s-keep",
        card_id: "c-keep",
        execution_id: "e-keep",
      }),
    );

    expect(alerts.dismiss({ ids: ["n-id"] })).toBe(1);
    expect(native.shown[0]?.closed).toBe(1);

    expect(alerts.dismiss({ sessionIds: ["s-shared"] })).toBe(1);
    expect(native.shown[1]?.closed).toBe(1);

    expect(alerts.dismiss({ cardIds: ["c-shared"] })).toBe(1);
    expect(native.shown[2]?.closed).toBe(1);

    expect(alerts.dismiss({ executionIds: ["e-shared"] })).toBe(1);
    expect(native.shown[3]?.closed).toBe(1);

    expect(native.shown[4]?.closed).toBe(0);
    expect(alerts.dismiss({ ids: ["n-id"] })).toBe(0);
  });

  it("removes notifications from active tracking when closed or clicked by the user", () => {
    const alerts = createAlerts();
    alerts.show(notice({ id: "n-close", session_id: "s-1", card_id: "c-1" }));
    alerts.show(notice({ id: "n-click", session_id: "s-2", card_id: "c-2" }));

    native.shown[0]?.closeEvent();
    native.shown[1]?.click();

    expect(alerts.dismiss({ ids: ["n-close", "n-click"] })).toBe(0);
    expect(native.shown[0]?.closed).toBe(0);
    expect(native.shown[1]?.closed).toBe(0);
  });

  it("returns 0 safely for an empty filter", () => {
    const alerts = createAlerts();
    alerts.show(notice({ id: "n-1" }));
    expect(alerts.dismiss({})).toBe(0);
    expect(native.shown[0]?.closed).toBe(0);
  });
});
