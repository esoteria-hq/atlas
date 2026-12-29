// A calendar reminder or detected call offers recording; only the user's positive choice captures.
import { describe, expect, it, vi } from "vitest";
import {
  MeetingController,
  type MeetingPorts,
  type MeetingTake,
} from "../../src/main/meetings/controller";
import { RecorderStopUnconfirmed } from "../../src/main/meetings/stop-recorder";
import type { CaptureWarning } from "../../src/main/meetings/capture";
import type { Meeting } from "../../src/contract/generated";
import { micNeeded, recordingFrom } from "../../src/shared/meeting-words";

const MIC = micNeeded(process.platform);
const RECORDING = recordingFrom(process.platform);

const call: Meeting = {
  id: "buyer",
  title: "Buyer call",
  start: "2026-10-10T09:00:00Z",
  end: "2026-10-10T10:00:00Z",
  attendees: [],
  join_url: "https://meet.google.com/abc-defg-hij",
  transcript_state: "absent",
  brief_state: "absent",
  write_up_state: "absent",
};
function rig() {
  let now = Date.parse("2026-10-10T08:59:00Z");
  const decisions = new Map<string, number>();
  const ports: MeetingPorts = {
    now: () => now,
    idle: () => true,
    show: vi.fn(),
    changed: vi.fn(),
    open: vi.fn(async () => undefined),
    capture: vi.fn(async () => ({
      stop: vi.fn(async (): Promise<"saved"> => "saved"),
      ended: new Promise<void>(() => undefined),
    })),
    decided: (key) => (decisions.get(key) ?? 0) > now,
    decide: (key, until) => {
      decisions.set(key, until);
    },
    rest: vi.fn(),
    cue: vi.fn(),
    microphone: vi.fn(async () => true),
    micSettings: vi.fn(),
    repAddresses: () => [],
    openBrief: vi.fn(),
  };
  const controller = new MeetingController(ports);
  return {
    controller,
    ports,
    move: (ms: number) => {
      now += ms;
    },
  };
}
describe("meeting recording", () => {
  it("reminds two minutes before the meeting but never records without Yes", async () => {
    const { controller, ports } = rig();
    controller.tick([call], null);
    expect(ports.show).toHaveBeenCalledWith(
      expect.objectContaining({ kind: "meeting-offer", scheduled: true }),
    );
    expect(ports.capture).not.toHaveBeenCalled();
    await controller.answer(false);
    controller.tick([call], "google-meet");
    expect(ports.show).toHaveBeenCalledTimes(2);
    expect(ports.capture).not.toHaveBeenCalled();
  });
  it("joins and records only on consent, then finalizes exactly once on Stop", async () => {
    const { controller, ports } = rig();
    controller.tick([call], null);
    await controller.answer(true);
    expect(ports.open).toHaveBeenCalledWith(call.join_url);
    expect(ports.capture).toHaveBeenCalledWith(call);
    expect(controller.state.state).toBe("recording");
    await Promise.all([controller.stop(), controller.stop()]);
    expect(controller.state.state).toBe("idle");
    expect(ports.capture).toHaveBeenCalledTimes(1);
  });
  it("treats a timed-out or displaced offer as Not now across both detection lanes", async () => {
    const { controller, ports, move } = rig();
    controller.tick([call], "google-meet");
    controller.tick([call], "google-meet");
    move(61_000);
    controller.tick([call], "google-meet");
    controller.tick([call], "google-meet");
    expect(ports.capture).not.toHaveBeenCalled();
    expect(controller.offer).toBeNull();
    expect(ports.show).toHaveBeenCalledTimes(2);
  });
  it("a reminder that ran out unanswered asks once more as the meeting starts (live-test-fixes 25)", async () => {
    const { controller, ports, move } = rig();
    const soon = { ...call, start: "2026-10-10T09:01:00Z" };
    controller.tick([soon], null);
    expect(controller.offer?.meeting?.id).toBe("buyer");
    move(61_000);
    controller.tick([soon], null);
    expect(controller.offer).toBeNull();
    move(30_000);
    controller.tick([soon], null);
    expect(controller.offer).toBeNull();
    move(30_000);
    controller.tick([soon], null);
    expect(controller.offer?.meeting?.id).toBe("buyer");
    expect(ports.show).toHaveBeenLastCalledWith(
      expect.objectContaining({ kind: "meeting-offer", scheduled: true }),
    );
    move(61_000);
    controller.tick([soon], null);
    move(60_000);
    controller.tick([soon], null);
    expect(controller.offer).toBeNull();
    expect(ports.capture).not.toHaveBeenCalled();
  });
  it("a meeting cancelled after its reminder ran out isn't asked about again", () => {
    const { controller, move } = rig();
    const soon = { ...call, start: "2026-10-10T09:01:00Z" };
    controller.tick([soon], null);
    move(61_000);
    controller.tick([soon], null);
    move(60_000);
    controller.tick([], null);
    expect(controller.offer).toBeNull();
  });
  it("a detected unscheduled call offers Record Audio without a Join action", async () => {
    const { controller, ports } = rig();
    controller.tick([], "zoom");
    controller.tick([], "zoom");
    expect(ports.show).toHaveBeenCalledWith(expect.objectContaining({ scheduled: false }));
    await controller.answer(true);
    expect(ports.open).not.toHaveBeenCalled();
    expect(ports.capture).toHaveBeenCalledWith(null);
  });
  it("matches a browser's room rather than another invitation at the same time", async () => {
    const { controller, ports, move } = rig();
    move(60_000);
    controller.tick([call], "com.google.Chrome|https://meet.google.com/other-room");
    controller.tick([call], "com.google.Chrome|https://meet.google.com/other-room");
    await controller.answer(true);
    expect(ports.capture).toHaveBeenCalledWith(null);
    const matching = rig();
    matching.move(60_000);
    matching.controller.tick([call], `com.google.Chrome|${call.join_url}?authuser=1`);
    matching.controller.tick([call], `com.google.Chrome|${call.join_url}?authuser=1`);
    await matching.controller.answer(true);
    expect(matching.ports.capture).toHaveBeenCalledWith(call);
  });
});

it("does not lose a call that starts while the capsule is busy", () => {
  const { controller, ports } = rig();
  ports.idle = () => false;
  controller.tick([], "zoom");
  controller.tick([], "zoom");
  ports.idle = () => true;
  controller.tick([], "zoom");
  expect(controller.offer).not.toBeNull();
});
it("waits for confirmation and matches an early join by room", () => {
  const { controller, move } = rig();
  move(-29 * 60_000);
  const signal = `com.google.Chrome|${call.join_url}`;
  controller.tick([call], signal);
  expect(controller.offer).toBeNull();
  controller.tick([call], signal);
  expect(controller.offer?.meeting?.id).toBe("buyer");
});

it("keeps an in-person recording running until the rep stops it", async () => {
  const { controller, move } = rig();
  await controller.start(null);
  controller.tick([], null);
  move(61_000);
  controller.tick([], null);
  expect(controller.state.state).toBe("recording");
  await controller.stop();
});
it("withdraws an unanswered offer when the call ends", () => {
  const { controller } = rig();
  controller.tick([], "zoom");
  controller.tick([], "zoom");
  controller.tick([], null);
  expect(controller.offer).toBeNull();
});
it("does not re-ask after refusal and a short reconnect", async () => {
  const { controller } = rig();
  controller.tick([], "zoom");
  controller.tick([], "zoom");
  await controller.answer(false);
  for (let i = 0; i < 6; i++) controller.tick([], null);
  controller.tick([], "zoom");
  controller.tick([], "zoom");
  expect(controller.offer).toBeNull();
});
it("finishes the old room before asking to record a new room", async () => {
  const { controller } = rig();
  const first = "com.google.Chrome|https://meet.google.com/abc-defg-hij";
  const second = "com.google.Chrome|https://meet.google.com/new-room-now";
  controller.tick([], first);
  controller.tick([], first);
  await controller.answer(true);
  for (let i = 0; i < 3; i++) controller.tick([], second, { complete: true });
  await controller.stop();
  controller.tick([], second, { complete: true });
  expect(controller.offer).not.toBeNull();
  expect(controller.state.state).toBe("idle");
});

it("respects Stop after a manual recording adopts a detected call", async () => {
  const { controller } = rig();
  await controller.start(null);
  controller.tick([], "zoom");
  controller.tick([], "zoom");
  await controller.stop();
  controller.tick([], "zoom");
  controller.tick([], "zoom");
  expect(controller.offer).toBeNull();
});

describe("what the rep sees of a recording", () => {
  const rests = (ports: MeetingPorts) =>
    vi
      .mocked(ports.rest)
      .mock.calls.map(([view]) =>
        view?.kind === "meeting-check-in"
          ? Math.round((view.stopsAt - view.waitMs - view.startedAt) / 3_600_000)
          : view,
      );
  const notices = (ports: MeetingPorts) =>
    vi
      .mocked(ports.show)
      .mock.calls.flatMap(([view]) => (view.kind === "notice" ? [view.text] : []));

  function liveTake(on: ReturnType<typeof rig>, saved = true) {
    let end: () => void = () => undefined;
    let warn: (warning: "mic_silent" | "capture_stalled") => void = () => undefined;
    on.ports.capture = vi.fn(async () => ({
      stop: vi.fn(async (): Promise<"saved"> => {
        if (!saved) throw new Error("The recorder produced no audio.");
        return "saved";
      }),
      ended: new Promise<void>((resolve) => {
        end = resolve;
      }),
      onWarning: (listener: typeof warn) => {
        warn = listener;
      },
    }));
    return { end: () => end(), warn: (w: "mic_silent" | "capture_stalled") => warn(w) };
  }

  it("closes once the rep says Record, then says where the recording stops from", async () => {
    const { controller, ports } = rig();
    controller.tick([call], null);
    await controller.answer(true);

    expect(controller.state.state).toBe("recording");
    expect(vi.mocked(ports.show).mock.calls.map(([view]) => view.kind)).toEqual([
      "meeting-offer",
      "hidden",
      "notice",
    ]);
    expect(notices(ports)).toEqual([RECORDING]);
    expect(rests(ports)).toEqual([]);
  });

  it("never starts without the microphone: says where to allow it, and opens it", async () => {
    const { controller, ports } = rig();
    ports.microphone = vi.fn(async () => false);
    await expect(controller.start(null)).rejects.toThrow(MIC);
    expect(ports.capture).not.toHaveBeenCalled();
    expect(controller.state).toMatchObject({ state: "idle", problem: MIC, needs_mic: true });
    expect(ports.micSettings).toHaveBeenCalledOnce();
    expect(notices(ports)).toEqual([MIC]);
    expect(rests(ports)).toEqual([]);
    expect(ports.cue).toHaveBeenCalledWith("error");
  });

  it("a recorder that fails to start says why, and the capsule closes again", async () => {
    const { controller, ports } = rig();
    ports.capture = vi.fn(async () => {
      throw new Error("Atlas couldn't start recording. Try again, or restart Atlas.");
    });
    await expect(controller.start(null)).rejects.toThrow();
    expect(notices(ports)).toEqual([
      "Atlas couldn't start recording. Try again, or restart Atlas.",
    ]);
    expect(rests(ports)).toEqual([]);
  });

  it("the rep's Stop is said with its sound", async () => {
    const { controller, ports } = rig();
    await controller.start(null);
    await controller.stop();
    expect(notices(ports)).toEqual([
      RECORDING,
      "Stopped recording. The transcript will appear on the meeting.",
    ]);
    expect(ports.cue).toHaveBeenCalledWith("recording-stopped");
  });

  it("a meeting that ends on the calendar says so as it stops", async () => {
    const { controller, ports, move } = rig();
    controller.tick([call], null);
    await controller.answer(true);
    move(62 * 60_000);
    controller.tick([call], "google-meet");
    await vi.waitFor(() => expect(controller.state.state).toBe("idle"));
    expect(notices(ports)).toContain(
      "Your meeting ended, so Atlas stopped recording. The transcript will appear on the meeting.",
    );
  });

  it("asks every two hours, even while the call can't be told apart, and Keep recording keeps it", async () => {
    const { controller, ports, move } = rig();
    await controller.start(null);
    move(2 * 60 * 60_000);
    controller.tick([], null, { known: false });
    expect(rests(ports)).toEqual([2]);
    move(5_000);
    controller.tick([], null, { known: false });
    expect(rests(ports)).toEqual([2]);

    controller.keep();
    expect(rests(ports)).toEqual([2, null]);
    move(60 * 60_000);
    controller.tick([], null, { known: false });
    expect(controller.state.state).toBe("recording");

    move(60 * 60_000);
    controller.tick([], null, { known: false });
    expect(rests(ports)).toEqual([2, null, 4]);
  });

  it("an unanswered check-in stops the recording after a minute, and says why", async () => {
    const { controller, ports, move } = rig();
    await controller.start(null);
    move(2 * 60 * 60_000);
    controller.tick([], null, { known: false });
    move(59_000);
    controller.tick([], null, { known: false });
    expect(controller.state.state).toBe("recording");

    move(1_000);
    controller.tick([], null, { known: false });
    await vi.waitFor(() => expect(controller.state.state).toBe("idle"));
    expect(rests(ports).at(-1)).toBeNull();
    expect(notices(ports)).toContain(
      "No answer, so Atlas stopped recording. The transcript will appear on the meeting.",
    );
    expect(ports.cue).toHaveBeenCalledWith("recording-stopped");
  });

  it("a check-in under something the rep is doing waits its minute until it shows", async () => {
    const { controller, ports, move } = rig();
    await controller.start(null);
    move(2 * 60 * 60_000);
    controller.tick([], null, { known: false });
    ports.idle = () => false;
    move(5 * 60_000);
    controller.tick([], null, { known: false });
    expect(controller.state.state).toBe("recording");

    ports.idle = () => true;
    move(30_000);
    controller.tick([], null, { known: false });
    expect(controller.state.state).toBe("recording");
    move(30_000);
    controller.tick([], null, { known: false });
    await vi.waitFor(() => expect(controller.state.state).toBe("idle"));
  });

  it("a recorder that stops on its own is told, with what it kept", async () => {
    const r = rig();
    const take = liveTake(r);
    await r.controller.start(null);
    take.end();
    await vi.waitFor(() => expect(r.controller.state.state).toBe("idle"));
    expect(notices(r.ports)).toEqual([
      RECORDING,
      "Your recording stopped. What it caught is saved.",
    ]);
    expect(r.ports.cue).not.toHaveBeenCalledWith("recording-stopped");
  });

  it("a take that couldn't be kept is told by name, so the rep can write down what mattered", async () => {
    const r = rig();
    liveTake(r, false);
    await r.controller.start(call);
    await r.controller.stop();
    expect(r.controller.state).toMatchObject({
      state: "idle",
      problem: "This recording couldn't be saved: the recorder caught no audio.",
    });
    expect(notices(r.ports)).toContain(
      `Your recording of "Buyer call" couldn't be saved: the recorder caught no audio. Write down what mattered while it's fresh.`,
    );
  });

  it("says an interrupted stop was forced only after its audio was saved", async () => {
    const r = rig();
    let warning: (value: CaptureWarning) => void = () => {};
    let save: () => void = () => {};
    r.ports.capture = async () => ({
      ended: new Promise(() => {}),
      onWarning: (listener) => {
        warning = listener;
      },
      stop: async () => {
        warning("stop_forced");
        await new Promise<void>((resolve) => {
          save = resolve;
        });
        return "forced";
      },
    });
    await r.controller.start(null);
    const stopping = r.controller.stop();
    expect(r.controller.state.state).toBe("saving");
    expect(notices(r.ports)).toContain(
      "The recorder isn't responding. Atlas is forcing it to stop and checking the saved audio.",
    );
    expect(notices(r.ports)).not.toContain(
      "The recorder had to be stopped forcibly. What it caught is saved.",
    );
    save();
    await stopping;
    expect(r.controller.state.state).toBe("idle");
    expect(notices(r.ports)).toContain(
      "The recorder had to be stopped forcibly. What it caught is saved.",
    );
  });

  it("does not claim no audio when the recorder's exit could not be confirmed", async () => {
    const r = rig();
    r.ports.capture = async () => ({
      ended: new Promise(() => {}),
      stop: async () => {
        throw new RecorderStopUnconfirmed();
      },
    });
    await r.controller.start(null);
    await r.controller.stop();
    expect(r.controller.state).toMatchObject({
      state: "idle",
      problem:
        "Atlas couldn't confirm the recorder stopped. Any audio files already written are kept on this computer for recovery.",
    });
    expect(notices(r.ports)).not.toContain(
      "This recording couldn't be saved: the recorder caught no audio.",
    );
  });

  it("a silent microphone and a call gone quiet are told while it records", async () => {
    const r = rig();
    const take = liveTake(r);
    await r.controller.start(null);
    take.warn("mic_silent");
    take.warn("capture_stalled");
    expect(notices(r.ports)).toEqual([
      RECORDING,
      "Atlas can't hear your microphone. The other side of the call is still recorded.",
      "Atlas stopped hearing the call. Stop the recording and start a new one to keep going.",
    ]);
  });
});

describe("what an offer shows the rep", () => {
  const briefed: Meeting = {
    ...call,
    attendees: ["you@example.com", "dana.ruiz@acme.com", "mark-kim@acme.com", "Priya Shah"],
    brief_id: "brief-1",
    brief_state: "ready",
  };

  it("a meeting about to start carries its times, its app, who else is on it and its brief", () => {
    const { controller, ports } = rig();
    ports.repAddresses = () => ["You@Example.com"];

    controller.tick([briefed], null);

    expect(ports.show).toHaveBeenCalledWith({
      kind: "meeting-offer",
      title: "Buyer call",
      scheduled: true,
      closesAt: Date.parse("2026-10-10T09:00:00Z"),
      waitMs: 60_000,
      meeting: {
        start: briefed.start,
        end: briefed.end,
        app: "Google Meet",
        people: ["Dana Ruiz", "Mark Kim", "Priya Shah"],
        briefReady: true,
      },
    });
  });

  it("a detected call with no invite carries no meeting, only when it closes", () => {
    const { controller, ports } = rig();
    controller.tick([], "zoom");
    controller.tick([], "zoom");

    expect(ports.show).toHaveBeenCalledWith({
      kind: "meeting-offer",
      title: "Zoom meeting",
      scheduled: false,
      closesAt: Date.parse("2026-10-10T09:00:00Z"),
      waitMs: 60_000,
      meeting: null,
    });
  });

  it("Open brief opens the offered meeting's brief and leaves the offer up", () => {
    const { controller, ports } = rig();
    controller.tick([briefed], null);

    controller.openBrief();

    expect(ports.openBrief).toHaveBeenCalledWith("buyer");
    expect(controller.offer).not.toBeNull();
  });

  it("Open brief opens nothing while the brief isn't ready", () => {
    const { controller, ports } = rig();
    controller.tick([{ ...briefed, brief_state: "drafting" }], null);

    controller.openBrief();

    expect(ports.openBrief).not.toHaveBeenCalled();
  });
});

describe("what a check-in shows the rep", () => {
  it("carries when the take started and when no answer stops it", async () => {
    const { controller, ports, move } = rig();
    const started = Date.parse("2026-10-10T08:59:00Z");
    await controller.start(null);
    move(2 * 60 * 60_000);

    controller.tick([], null, { known: false });

    expect(ports.rest).toHaveBeenLastCalledWith({
      kind: "meeting-check-in",
      title: "Unscheduled meeting",
      startedAt: started,
      stopsAt: started + 2 * 60 * 60_000 + 60_000,
      waitMs: 60_000,
    });
  });

  it("under something the rep is doing, comes back with its minute starting again", async () => {
    const { controller, ports, move } = rig();
    const started = Date.parse("2026-10-10T08:59:00Z");
    await controller.start(null);
    move(2 * 60 * 60_000);
    controller.tick([], null, { known: false });
    ports.idle = () => false;
    move(5 * 60_000);

    controller.tick([], null, { known: false });

    expect(ports.rest).toHaveBeenLastCalledWith(
      expect.objectContaining({ stopsAt: started + 2 * 60 * 60_000 + 5 * 60_000 + 60_000 }),
    );
  });
});

describe("stale start and open races", () => {
  it("ignores a superseded start resolving mic true without clobbering the newer start or its beginning promise", async () => {
    const { controller, ports } = rig();
    let resolveMic1: ((ok: boolean) => void) | undefined;
    let micCalls = 0;
    ports.microphone = vi.fn(
      () =>
        new Promise<boolean>((resolve) => {
          micCalls += 1;
          if (micCalls === 1) resolveMic1 = resolve;
          else resolve(true);
        }),
    );

    let resolveCap2: ((take: MeetingTake) => void) | undefined;
    const stopTake2 = vi.fn(async (): Promise<"saved"> => "saved");
    ports.capture = vi.fn(
      () =>
        new Promise<MeetingTake>((resolve) => {
          resolveCap2 = resolve;
        }),
    );

    const start1 = controller.start(null);
    await controller.stop();
    const start2 = controller.start(null);
    await vi.waitFor(() => expect(ports.capture).toHaveBeenCalledTimes(1));

    resolveMic1?.(true);
    await start1;
    expect(controller.state.state).toBe("starting");

    const stopping = controller.stop();
    resolveCap2?.({ stop: stopTake2, ended: new Promise<void>(() => undefined) });
    await start2;
    await stopping;

    expect(ports.capture).toHaveBeenCalledTimes(1);
    expect(stopTake2).toHaveBeenCalledTimes(1);
    expect(controller.state.state).toBe("idle");
  });

  it("ignores a superseded start whose mic prompt resolves false or rejects without disturbing the active recording", async () => {
    for (const outcome of ["false", "reject"] as const) {
      const { controller, ports } = rig();
      let resolveMic1: ((ok: boolean) => void) | undefined;
      let rejectMic1: ((error: Error) => void) | undefined;
      let micCalls = 0;
      ports.microphone = vi.fn(
        () =>
          new Promise<boolean>((resolve, reject) => {
            micCalls += 1;
            if (micCalls === 1) {
              resolveMic1 = resolve;
              rejectMic1 = reject;
            } else {
              resolve(true);
            }
          }),
      );

      const start1 = controller.start(null);
      await controller.stop();
      await controller.start(null);
      expect(controller.state.state).toBe("recording");

      if (outcome === "false") resolveMic1?.(false);
      else rejectMic1?.(new Error("mic dialog failed"));
      await expect(start1).resolves.toBeUndefined();

      expect(controller.state.state).toBe("recording");
      expect(controller.state.problem).toBeNull();
      expect(controller.state.needs_mic).toBe(false);
      expect(ports.micSettings).not.toHaveBeenCalled();
      expect(ports.cue).not.toHaveBeenCalledWith("error");
      const shownNotices = vi
        .mocked(ports.show)
        .mock.calls.flatMap(([view]) => (view.kind === "notice" ? [view.text] : []));
      expect(shownNotices).toEqual([RECORDING]);
    }
  });

  it("does not overwrite an active recording when a stale answer() open() rejects", async () => {
    const { controller, ports } = rig();
    let rejectOpen: ((error: Error) => void) | undefined;
    ports.open = vi.fn(
      () =>
        new Promise<void>((_resolve, reject) => {
          rejectOpen = reject;
        }),
    );

    controller.tick([call], null);
    const answering = controller.answer(true);
    await controller.start(null);
    expect(controller.state.state).toBe("recording");

    rejectOpen?.(new Error("browser failed"));
    await answering;

    expect(controller.state.state).toBe("recording");
    expect(controller.state.problem).toBeNull();
  });
});
