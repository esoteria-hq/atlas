// Meeting capture lives for the app's lifetime: reminders, consent, Stop, recovery and retry.
import { randomUUID } from "node:crypto";
import { rm } from "node:fs/promises";
import { join } from "node:path";
import { app, BrowserWindow, powerMonitor, shell } from "electron";
import { answer, tell } from "../answer";
import { meetingsEdge } from "../../preload/edges/meetings";
import type { Meeting, MeetingCaptureState } from "../../contract/generated";
import type { CapsuleWindow } from "../capsule";
import type { EngineClient } from "../../shared/engine-client";
import { readConnection, type Connection } from "../connection";
import { recordingMicrophones, nativeMicrophones } from "../../shared/audio-preferences";
import { readAudioPreferences, readDesktopState } from "../desktop-state";
import type { KeyPort } from "../global-key";
import { micSettingsUrl } from "../grants";
import { helperPath } from "../helper";
import { verifyHelper } from "../verify-run";
import { isOutsideLink } from "../links";
import { askMicrophone, microphoneAllowed as micAllowed, microphoneStatus } from "../mic-ask";
import { showMainPage } from "../windows";
import { MeetingCalendar } from "./calendar-feed";
import { captureMeeting } from "./capture";
import { MeetingController, type MeetingPorts, type MeetingTake } from "./controller";
import { MeetingDecisions } from "./decisions";
import { CallDetector } from "./detection";
import { ensureDiarizerModel, takeSpeakers } from "./diarizer";
import { MeetingOutbox, type LiveMeeting } from "./outbox";
import { TakeAsides } from "./asides";
import { atlasHome } from "../atlas-home";

let running: MeetingRuntime | null = null;

export function startMeetings(
  capsule: CapsuleWindow,
  escape: KeyPort,
  engine: EngineClient,
): MeetingController {
  running = new MeetingRuntime(capsule, escape, engine);
  return running.controller;
}

/** How long Sign out waits for the recordings to reach the user's Atlas before it ends the key. */
const SEND_BEFORE_SIGN_OUT_MS = 2 * 60_000;

/** Sign out, while the key still works: stops a meeting still recording, as a quit does, and sends
 * it and every recording waiting to the user's Atlas, for up to two minutes. What isn't sent by
 * then goes with `forgetMeetings`. */
export async function sendMeetingsBeforeSignOut(): Promise<void> {
  await running?.sendBeforeSignOut();
}

/** Sign out: stops a meeting still recording, so quitting can't save it after, then deletes every
 * recording waiting to be sent. */
export async function forgetMeetings(): Promise<void> {
  if (running) await running.forget();
  else await rm(join(atlasHome(), "meeting-outbox"), { recursive: true, force: true });
}

class MeetingRuntime {
  readonly controller: MeetingController;
  private dialed: Connection | null = readConnection();
  private readonly decisions = new MeetingDecisions();
  private readonly outbox: MeetingOutbox;
  private readonly timer: ReturnType<typeof setInterval>;
  private readonly stopCalendarEvents: () => void;
  private pending = 0;
  private uploadProblem: string | null = null;
  private readonly calendar: MeetingCalendar;
  private reading = false;
  private quitting = false;
  private onboarded = false;
  private readonly detector = new CallDetector(helperPath());

  constructor(
    private readonly capsule: CapsuleWindow,
    private readonly escape: KeyPort,
    private readonly engine: EngineClient,
  ) {
    this.calendar = new MeetingCalendar(
      (params) => this.engine.request("calendar.list", params),
      readConnection,
    );
    const offPages = this.engine.onProfileEvent("pages.changed", ({ payload: { pages } }) => {
      if (pages.includes("calendar")) this.calendar.invalidate();
    });
    const offConnections = this.engine.onProfileEvent("connections.changed", () => {
      this.calendar.invalidate();
    });
    this.stopCalendarEvents = () => {
      offPages();
      offConnections();
    };
    const infer = takeSpeakers(helperPath());
    this.outbox = new MeetingOutbox(
      join(atlasHome(), "meeting-outbox"),
      async (server, params) => {
        if (this.dialed?.token !== server.token || this.dialed.serverUrl !== server.serverUrl) {
          this.dialed = server;
          this.engine.close();
          this.engine.start();
          throw new Error("Atlas is reconnecting.");
        }
        return this.engine.request("recording.register", params);
      },
      readConnection,
      async (audio) => {
        if (process.platform !== "darwin") return [];
        const result = await infer(audio);
        return "turns" in result ? result.turns : [];
      },
      (count, problem) => {
        this.pending = count;
        this.uploadProblem = problem;
        this.publish();
      },
    );
    this.controller = new MeetingController(this.ports());
    capsule.onMeetingDisplaced = () => {
      this.controller.dismiss(false);
      escape.disarm();
    };
    this.timer = setInterval(() => {
      void this.poll();
      void this.outbox.recover().then(() => this.outbox.replay());
    }, 5000);
    void this.outbox.recover().then(() => this.outbox.replay());
    if (process.platform === "darwin")
      void readDesktopState().then(({ onboarded }) => {
        if (onboarded) {
          this.onboarded = true;
          void ensureDiarizerModel();
        }
      });
    this.installIpc();
    this.installLifecycle();
  }

  // Stopped as a quit is, saying nothing: the window is about to open again, signed out.
  async sendBeforeSignOut(): Promise<void> {
    if (this.controller.state.state !== "idle") await this.controller.stop("quit");
    await this.outbox.sendNow(SEND_BEFORE_SIGN_OUT_MS);
  }

  async forget(): Promise<void> {
    if (this.controller.state.state !== "idle") await this.controller.stop("quit");
    await this.outbox.forget();
  }

  private ports(): MeetingPorts {
    return {
      now: Date.now,
      idle: () => this.capsule.idle,
      show: (view) => {
        if (view.kind === "meeting-offer") this.escape.arm(() => this.controller.dismiss());
        else this.escape.disarm();
        this.capsule.show(view, "meeting");
      },
      rest: (view) => this.capsule.rest(view),
      cue: (kind) => this.capsule.cue(kind),
      // A verify run's stand-in helper records a file of the run's, with no microphone.
      microphone: () => (verifyHelper() ? Promise.resolve(true) : microphoneAllowed()),
      micSettings: () => {
        const url = micSettingsUrl(process.platform);
        if (url) void shell.openExternal(url);
      },
      changed: () => this.publish(),
      open: async (url) => {
        if (!isOutsideLink(url) || !/^https:\/\//i.test(url))
          throw new Error("Invalid meeting link.");
        await shell.openExternal(url);
      },
      decided: (key) => this.decisions.has(key),
      decide: (key, until) => this.decisions.keep(key, until),
      repAddresses: () => this.calendar.repAddresses(),
      openBrief: (id) => showMainPage({ section: "meeting", id, tab: "brief" }),
      capture: (meeting) => this.capture(meeting),
    };
  }

  private state(): MeetingCaptureState {
    return {
      ...this.controller.state,
      pending_uploads: this.pending,
      problem: this.controller.state.problem || this.uploadProblem,
    };
  }
  private publish(): void {
    for (const window of BrowserWindow.getAllWindows())
      tell(window.webContents, meetingsEdge.part.onState, this.state());
  }

  private async capture(meeting: Meeting | null): Promise<MeetingTake> {
    if (!this.onboarded) {
      if (!(await readDesktopState()).onboarded)
        throw new Error("Finish setting up Atlas before recording.");
      this.onboarded = true;
    }
    const live: LiveMeeting = {
      recording_id: randomUUID(),
      meeting_id: meeting?.id ?? null,
      title: meeting?.title || this.controller.state.title || "Unscheduled meeting",
      started_at: new Date().toISOString(),
    };
    await this.outbox.begin(live);
    const take = await captureMeeting({
      binary: verifyHelper() ?? helperPath(),
      path: this.outbox.audio(live.recording_id),
      microphones: nativeMicrophones(
        recordingMicrophones({ preferences: await readAudioPreferences(), meeting: true }),
      ),
    }).catch((error: unknown) => {
      this.outbox.release(live.recording_id);
      throw error;
    });
    const zero = Date.now();
    const asides = new TakeAsides(zero);
    const unlisten = this.capsule.onMic((open) => asides.mic(open, Date.now()));
    let saved: ReturnType<MeetingTake["stop"]> | null = null;
    return {
      ended: take.ended.then(() => undefined),
      onWarning: (listener) => take.onWarning(listener),
      stop: (reason) => {
        unlisten();
        saved ??= take
          .stop()
          .then(async (code): ReturnType<MeetingTake["stop"]> => {
            await this.outbox.finish(live, new Date().toISOString(), {
              ended_by: code !== 0 ? "external" : (reason ?? null),
              capture_loss_ms: take.meter.captureLossMs,
              stalled_ms: take.meter.stalledMs,
              mic_silent: take.meter.micSilent,
              asides: asides.spans(Date.now()),
            });
            if (code === "forced") return "forced";
            return code !== 0 ? "interrupted" : "saved";
          })
          .finally(() => this.outbox.release(live.recording_id));
        return saved;
      },
    };
  }

  private async poll(): Promise<void> {
    if (this.reading || this.quitting) return;
    this.reading = true;
    try {
      if (!this.onboarded) {
        if (!(await readDesktopState()).onboarded) return;
        this.onboarded = true;
      }
      const server = readConnection();
      if (server?.token !== this.dialed?.token || server?.serverUrl !== this.dialed?.serverUrl) {
        this.dialed = server;
        this.engine.close();
        this.engine.start();
      }
      const meetings = this.calendar.meetings(Date.now());
      if (this.quitting) return;
      const reading = await this.detector.read(
        meetings,
        this.controller.state.state === "recording",
      );
      this.controller.tick(meetings, reading.signal, reading);
    } catch {
      if (this.controller.state.state === "recording")
        this.controller.tick([], null, { known: false });
    } finally {
      this.reading = false;
    }
  }

  private installIpc(): void {
    const allowed = (sender: Electron.WebContents) =>
      !this.capsule.owns(sender) && BrowserWindow.fromWebContents(sender) !== null;
    answer(meetingsEdge, {
      state: () => this.state(),
      start: async (event, meetingId: unknown) => {
        if (!allowed(event.sender) || (meetingId !== null && typeof meetingId !== "string"))
          throw new Error("Invalid meeting.");
        if (meetingId === null) return this.controller.start(null);
        const result = await this.engine.request("meeting.get", { meeting_id: meetingId });
        if (!result.meeting || result.meeting.all_day || result.meeting.declined)
          throw new Error("Atlas cannot record this meeting.");
        await this.controller.start(result.meeting);
      },
      stop: (event) => (allowed(event.sender) ? this.controller.stop() : undefined),
    });
  }

  private installLifecycle(): void {
    const pause = () => {
      this.controller.dismiss();
      void this.controller.stop("external");
    };
    powerMonitor.on("suspend", pause);
    powerMonitor.on("lock-screen", pause);
    app.on("before-quit", (event) => {
      if (this.quitting || event.defaultPrevented) return;
      this.quitting = true;
      this.calendar.close();
      clearInterval(this.timer);
      this.controller.dismiss();
      if (this.controller.state.state !== "idle") {
        event.preventDefault();
        void this.controller.stop("quit").finally(() => app.quit());
      }
    });
    app.on("will-quit", () => {
      clearInterval(this.timer);
      this.stopCalendarEvents();
    });
  }
}

/** Whether the microphone may be used for a recording: on a Mac, one never asked about shows the
 * system's prompt first, the same one onboarding's Allow shows (`askMicrophone`); Windows reads
 * its switch. */
async function microphoneAllowed(): Promise<boolean> {
  const status = microphoneStatus();
  if (micAllowed(status, process.platform)) return true;
  if (status === "not-determined" && process.platform === "darwin") return askMicrophone();
  return false;
}
