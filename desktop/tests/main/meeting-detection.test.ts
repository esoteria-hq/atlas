// OS evidence detects background calls without mistaking unreadable tabs for an ended call.
import { expect, it } from "vitest";
import { MeetingController } from "../../src/main/meetings/controller";
import { CallDetector } from "../../src/main/meetings/detection";
it("finds a background Meet tab and keeps it while another tab is foreground", async () => {
  const detector = new CallDetector(
    "helper",
    async (binary, args) => {
      if (binary === "helper") return "com.google.Chrome";
      if (args.join(" ").includes("URL"))
        return "https://example.com\nhttps://meet.google.com/abc-defg-hij";
      return "";
    },
    "darwin",
  );
  expect((await detector.read([])).signal).toBe(
    "com.google.Chrome|https://meet.google.com/abc-defg-hij",
  );
});
it("falls back to window titles when Arc cannot expose its tabs", async () => {
  const detector = new CallDetector(
    "helper",
    async (binary, args) => {
      if (binary === "helper") return "company.thebrowser.Browser";
      return args.join(" ").includes("System Events") ? "Meet – abc-defg-hij" : null;
    },
    "darwin",
  );
  expect((await detector.read([])).signal).toBe(
    "company.thebrowser.Browser|https://meet.google.com/abc-defg-hij",
  );
});

it("separates consecutive calls even when the previous room tab stays open", async () => {
  let active = "https://meet.google.com/abc-defg-hij";
  let now = Date.parse("2026-10-10T09:00:00Z");
  const detector = new CallDetector(
    "helper",
    async (binary, args) => {
      if (binary === "helper") return "com.google.Chrome";
      return args.join(" ").includes("URL of tabs")
        ? `${active}\nhttps://meet.google.com/abc-defg-hij`
        : active;
    },
    "darwin",
  );
  const controller = new MeetingController({
    now: () => now,
    idle: () => true,
    show: () => undefined,
    changed: () => undefined,
    open: async () => undefined,
    capture: async () => ({
      stop: async () => "saved",
      ended: new Promise<void>(() => undefined),
    }),
    decided: () => false,
    decide: () => undefined,
    rest: () => undefined,
    cue: () => undefined,
    microphone: async () => true,
    micSettings: () => undefined,
    repAddresses: () => [],
    openBrief: () => undefined,
  });
  for (let i = 0; i < 2; i++) {
    const read = await detector.read([]);
    controller.tick([], read.signal, read);
  }
  await controller.answer(true);
  active = "https://meet.google.com/new-room-now";
  for (let i = 0; i < 24; i++) {
    now += 5000;
    const read = await detector.read([], true);
    controller.tick([], read.signal, read);
  }
  expect(controller.state.state).not.toBe("recording");
  await controller.stop();
  const read = await detector.read([]);
  controller.tick([], read.signal, read);
  expect(controller.offer?.detected).toContain("new-room-now");
});

it("on Linux never spawns tasklist.exe, osascript or a missing helper", async () => {
  const probed: string[] = [];
  const detector = new CallDetector(
    "helper",
    async (binary) => {
      probed.push(binary);
      return null;
    },
    "linux",
  );
  const read = await detector.read([]);
  expect(read).toEqual({ signal: null, known: false, complete: false });
  expect(probed).toEqual([]);
});
