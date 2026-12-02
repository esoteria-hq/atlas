// First-run onboarding unlocks manual recording in the already-open tray.
import { expect, it, vi } from "vitest";
import { MeetingController } from "../../src/main/meetings/controller";
import { createTray } from "../../src/main/tray";
const native = vi.hoisted(() => ({ menu: [] as { label?: string; enabled?: boolean }[] }));
vi.mock("electron", () => ({
  app: { on: () => undefined, quit: () => undefined },
  nativeImage: {
    createFromPath: () => ({ setTemplateImage: () => undefined, isEmpty: () => false }),
  },
  Menu: {
    buildFromTemplate: (rows: typeof native.menu) => {
      native.menu = rows;
      return Object.assign(rows, { items: [], on: () => undefined });
    },
  },
  Tray: class {
    setToolTip() {}
    on() {}
    setContextMenu(rows: typeof native.menu) {
      native.menu = rows;
    }
  },
}));
it("enables Record a meeting as soon as onboarding finishes", () => {
  let ready = false;
  const controller = new MeetingController({
    now: Date.now,
    idle: () => true,
    show: () => undefined,
    changed: () => undefined,
    open: async () => undefined,
    capture: async () => {
      throw new Error("Not capturing in this test");
    },
    decided: () => false,
    decide: () => undefined,
    rest: () => undefined,
    cue: () => undefined,
    microphone: async () => true,
    micSettings: () => undefined,
    repAddresses: () => [],
    openBrief: () => undefined,
  });
  createTray({
    state: () => ({
      onboarded: ready,
      keysReady: true,
      micAllowed: true,
      connection: "open",
      reach: "open",
      dictate: "idle",
      compose: "idle",
      meeting: controller.state,
      update: {
        current: "0.1.0",
        latest: null,
        available: false,
        tooOld: false,
        checks: false,
        canUpdate: false,
        phase: "idle",
      },
    }),
    onChange: (listener) => controller.subscribe(listener),
    open: () => undefined,
    dictate: () => undefined,
    compose: () => undefined,
    record: () => controller.start(null),
    install: async () => null,
    notice: () => undefined,
  });
  expect(native.menu.find((row) => row.label === "Record a meeting")?.enabled).toBe(false);
  ready = true;
  controller.refresh();
  expect(native.menu.find((row) => row.label === "Record a meeting")?.enabled).toBe(true);
});
