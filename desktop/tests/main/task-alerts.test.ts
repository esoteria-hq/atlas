// A notification says what its card needs and the card's heading, once per notice on this Device.
import { chmodSync, existsSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { NotificationTarget, TaskNotification } from "../../src/contract/generated";
import { taskAlerts } from "../../src/main/task-alerts";
import { createNeeds } from "../../src/main/needs";
import type { NeedsAct, NeedsMenuItem } from "../../src/shared/needs-summary";

const native = vi.hoisted(() => ({
  shown: [] as {
    title: string;
    body: string;
    actions?: { text: string }[];
    click: () => void;
    action: (index: number) => void;
  }[],
}));
vi.mock("electron", () => ({
  Notification: class {
    static isSupported = () => true;
    private click: () => void = () => undefined;
    private act: (event: unknown, index: number) => void = () => undefined;
    constructor(
      private readonly options: { title: string; body: string; actions?: { text: string }[] },
    ) {}
    on(event: string, listener: (event: unknown, index: number) => void) {
      if (event === "click") this.click = () => listener(undefined, 0);
      if (event === "action") this.act = listener;
    }
    show() {
      native.shown.push({
        ...this.options,
        click: () => this.click(),
        action: (index) => this.act(undefined, index),
      });
    }
  },
}));

const notice = (overrides: Partial<TaskNotification> = {}): TaskNotification => ({
  id: "notice-1",
  task_id: "work-1",
  session_id: "session-1",
  execution_id: "work-1",
  meeting_id: null,
  document_id: null,
  person_id: null,
  kind: "approval",
  heading: "Reply to Priya to lock in the $30k pilot",
  created_at: 1,
  ...overrides,
});

function alerts(inFront?: () => boolean) {
  const opened: NotificationTarget[] = [];
  const shown = taskAlerts(
    mkdtempSync(join(tmpdir(), "atlas-alerts-")),
    (target) => opened.push(target),
    inFront,
  );
  return { shown, opened };
}

describe("notifications", () => {
  beforeEach(() => {
    native.shown = [];
  });

  it.each([
    ["approval", "Needs your yes"],
    ["question", "Needs your answer"],
    ["stuck", "Paused"],
  ] as const)("a %s card's notice says what it needs and its heading", (kind, needs) => {
    const { shown } = alerts();
    expect(shown.show(notice({ kind, heading: "Weekly prospects" }))).toBe(true);
    expect(native.shown.map(({ title, body }) => ({ title, body }))).toEqual([
      { title: needs, body: "Weekly prospects" },
    ]);
  });

  it("clicking it opens that card", () => {
    const { shown, opened } = alerts();
    shown.show(notice({ card_id: "draft-1" }));
    native.shown[0]?.click();
    expect(opened).toEqual([
      {
        session_id: "session-1",
        execution_id: "work-1",
        meeting_id: null,
        document_id: null,
        person_id: null,
        card_id: "draft-1",
      },
    ]);
  });

  it("shows each notice once on this Device", () => {
    const { shown } = alerts();
    expect(shown.show(notice())).toBe(true);
    expect(shown.show(notice())).toBe(true);
    expect(native.shown).toHaveLength(1);
  });

  it("shows none while Atlas's window is in front: the window's toast says it", () => {
    let inFront = true;
    const { shown } = alerts(() => inFront);
    expect(shown.show(notice())).toBe(false);
    expect(native.shown).toEqual([]);
    inFront = false;
    expect(shown.show(notice())).toBe(true);
    expect(native.shown).toHaveLength(1);
  });

  it("stays quiet if Atlas comes forward while the card is being placed", async () => {
    let inFront = false;
    let place: (rings: boolean) => void = () => undefined;
    const placement = new Promise<boolean>((resolve) => {
      place = resolve;
    });
    const shown = taskAlerts(
      mkdtempSync(join(tmpdir(), "atlas-alerts-")),
      () => undefined,
      () => inFront,
      undefined,
      () => placement,
    );
    const result = shown.show(notice());
    inFront = true;
    place(true);
    expect(await result).toBe(false);
    expect(native.shown).toEqual([]);
  });

  it("touches no file at launch, and keeps this Device's id from its first ask, across restarts", () => {
    const folder = mkdtempSync(join(tmpdir(), "atlas-alerts-"));
    const path = join(folder, "task-alerts.json");
    const first = taskAlerts(folder, vi.fn());
    expect(existsSync(path)).toBe(false);
    const device = first.deviceId();
    expect(JSON.parse(readFileSync(path, "utf8"))).toMatchObject({ device });
    expect(taskAlerts(folder, vi.fn()).deviceId()).toBe(device);
  });

  it.each([
    ["not JSON", "{ not json"],
    ["a list", '["device-1"]'],
    ["an id that is not text", '{"device":7,"shown":["notice-1"]}'],
  ])("a file an older or broken app left gets a new id on the first ask: %s", (_, contents) => {
    const folder = mkdtempSync(join(tmpdir(), "atlas-alerts-"));
    const path = join(folder, "task-alerts.json");
    writeFileSync(path, contents);
    const device = taskAlerts(folder, vi.fn()).deviceId();
    expect(device).toMatch(/^[0-9a-f-]{36}$/);
    expect(JSON.parse(readFileSync(path, "utf8"))).toEqual({ device, shown: [] });
  });

  it("forgets a shown notice it can't read, and keeps the ones it can", () => {
    const folder = mkdtempSync(join(tmpdir(), "atlas-alerts-"));
    writeFileSync(
      join(folder, "task-alerts.json"),
      JSON.stringify({ device: "device-1", shown: [7, "notice-1"] }),
    );
    const { show, deviceId } = taskAlerts(folder, vi.fn());
    expect(deviceId()).toBe("device-1");
    expect(show(notice())).toBe(true);
    expect(native.shown).toEqual([]);
  });

  it.skipIf(process.platform === "win32")(
    "does not cache fresh defaults or overwrite task-alerts.json after a transient read failure",
    () => {
      const folder = mkdtempSync(join(tmpdir(), "atlas-alerts-"));
      const path = join(folder, "task-alerts.json");
      const persisted = { device: "device-original", shown: ["notice-1"] };
      writeFileSync(path, JSON.stringify(persisted), { mode: 0o600 });
      const instance = taskAlerts(folder, vi.fn());

      chmodSync(path, 0o000);
      try {
        expect(() => instance.deviceId()).toThrow();
      } finally {
        chmodSync(path, 0o600);
      }

      expect(instance.deviceId()).toBe("device-original");
      expect(instance.show(notice({ id: "notice-1" }))).toBe(true);
      expect(native.shown).toEqual([]);
      expect(JSON.parse(readFileSync(path, "utf8"))).toEqual(persisted);
    },
  );

  it("refuses a notice for anything but a card that needs the user", () => {
    const { shown } = alerts();
    const finished = { ...notice(), kind: "completed" } as unknown as TaskNotification;
    expect(shown.show(finished)).toBe(false);
    expect(shown.show(notice({ heading: "" }))).toBe(false);
    expect(shown.show(notice({ execution_id: "../work" }))).toBe(false);
    expect(native.shown).toEqual([]);
  });
});

describe("an everyday card's keys", () => {
  beforeEach(() => {
    native.shown = [];
  });

  it("shows the same revision its buttons decide when a queued card changes before posting", async () => {
    const decisions: NeedsAct[] = [];
    const needs = createNeeds({
      act: (decision) => decisions.push(decision),
      openCard: () => undefined,
      openTarget: () => undefined,
      openNeedsYou: () => undefined,
    });
    const shown = taskAlerts(
      mkdtempSync(join(tmpdir(), "atlas-alerts-")),
      () => undefined,
      undefined,
      needs.keysFor,
      needs.rings,
    );
    const posting = shown.show(notice({ card_id: "c-slack", heading: "Send the old pilot terms" }));
    const item: NeedsMenuItem = {
      key: "card:c-slack",
      kind: "yes",
      now: true,
      title: "Send the revised pilot terms",
      cardId: "c-slack",
      contentRevision: 2,
      yesWord: "Send",
      open: { card: "c-slack" },
    };
    needs.set({ count: 1, now: 1, ringing: ["c-slack"], quiet: [], items: [item] });
    expect(await posting).toBe(true);
    expect(native.shown.at(-1)?.body).toBe("Send the revised pilot terms");
    needs.set({
      count: 1,
      now: 1,
      ringing: ["c-slack"],
      quiet: [],
      items: [{ ...item, contentRevision: 3, title: "Send different pilot terms" }],
    });
    native.shown.at(-1)?.action(0);
    expect(decisions).toEqual([{ cardId: "c-slack", contentRevision: 2, verb: "approve" }]);
  });

  it("a yes notice carries the card's own yes and Not now, which press them", () => {
    const pressed: number[] = [];
    const shown = taskAlerts(
      mkdtempSync(join(tmpdir(), "atlas-alerts-")),
      () => undefined,
      undefined,
      (cardId) =>
        cardId === "c-slack"
          ? {
              title: "Slack to #deals",
              words: ["Send", "Not now"],
              press: (index) => pressed.push(index),
            }
          : { title: null, words: [], press: () => undefined },
    );
    shown.show(notice({ card_id: "c-slack" }));
    expect(native.shown.at(-1)?.actions?.map((one) => one.text)).toEqual(["Send", "Not now"]);
    native.shown.at(-1)?.action(0);
    expect(pressed).toEqual([0]);
    shown.show(notice({ id: "notice-2", kind: "question", card_id: "c-slack" }));
    expect(native.shown.at(-1)?.actions).toBeUndefined();
  });
});

describe("what rings", () => {
  beforeEach(() => {
    native.shown = [];
  });

  const gated = (ringing: readonly string[]) =>
    taskAlerts(
      mkdtempSync(join(tmpdir(), "atlas-alerts-")),
      () => undefined,
      undefined,
      undefined,
      async (cardId) => ringing.includes(cardId ?? ""),
    );

  it("a draft that holds Atlas's work up rings; one that can wait stays in the window", async () => {
    const shown = gated(["c-now"]);
    expect(await shown.show(notice({ card_id: "c-later" }))).toBe(false);
    expect(native.shown).toEqual([]);
    expect(await shown.show(notice({ id: "notice-2", card_id: "c-now" }))).toBe(true);
    expect(native.shown.map((one) => one.title)).toEqual(["Needs your yes"]);
  });

  it("a question or a fix only the user can make always rings", async () => {
    const shown = gated([]);
    expect(await shown.show(notice({ kind: "question", card_id: null }))).toBe(true);
    expect(await shown.show(notice({ id: "notice-2", kind: "stuck", card_id: null }))).toBe(true);
    expect(native.shown).toHaveLength(2);
  });
});
