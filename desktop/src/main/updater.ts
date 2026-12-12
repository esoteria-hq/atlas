// Desktop update transaction: background downloads, guarded install, and verified relaunch.
import {
  compareVersions,
  isDesktopVersion,
  MAX_BUILD_AGE_DAYS,
  type ReleaseChannel,
} from "../shared/client-version";
import type { Compatibility } from "../contract/generated";
import type { UpdateState } from "../preload/bridge";
import type { ReleaseNotes } from "../shared/release-notes";
import { canMove } from "../shared/update-phase";

const DAY_MS = 24 * 3600_000;
const DEFAULT_WAIT_MS = 120_000;
const DEFAULT_POLL_MS = 500;

export const CANT_INSTALL =
  "This build cannot start an update from here. Reinstall Atlas to update it.";
export const MOVE_REQUIRED_ERROR = "Move Atlas to Applications to update.";
export const SHUTDOWN_ERROR = "Atlas cannot start the update while shutdown is in progress.";
const BUSY_ERROR =
  "Finish or close Dictate and Compose, stop any meeting recording, and wait for Device work before updating Atlas.";
export const WAIT_TIMED_OUT =
  "Active work is still running. Finish it or choose Stop and update to restart Atlas now.";

export interface DesktopTarget {
  version: string;
  commit: string;
  available: boolean;
  /** What the feed says is new in this version; absent or null when it says nothing. */
  notes?: ReleaseNotes | null;
}

export interface UpdateDriver {
  check(): Promise<DesktopTarget>;
  download(target: DesktopTarget, progress: (percent: number) => void): Promise<void>;
  prepare(): Promise<void>;
  install(relaunch: boolean): void;
}

export interface UpdateReceipt {
  version: string;
  commit: string;
}

/** Release channel selection and persistence for the updater. */
interface UpdateChannelPort {
  /** Release channel this computer checks ("stable" or "nightly"). */
  current: ReleaseChannel;
  /** Persists a newly selected channel before the updater re-checks. */
  onChange(channel: ReleaseChannel): void;
}

/** Timing knobs for waiting on active work before starting an explicit update. */
interface UpdateWaitOptions {
  /** How long explicit install() waits for active work to finish (default 120_000 ms). */
  waitMs?: number;
  /** Polling interval while waiting for active work to finish (default 500 ms). */
  pollMs?: number;
}

export interface UpdaterPorts extends UpdateWaitOptions {
  current: string;
  build: string | null;
  /** When this build was made, in ms; null when it can't say, and then its age never counts. */
  builtAt: number | null;
  /** What is new in this build, as its package carries it; absent or null when it has none. */
  notes?: ReleaseNotes | null;
  /** Release channel this computer checks and persists when changed; defaults to "stable". */
  channel?: UpdateChannelPort;
  now?(): number;
  driver?: UpdateDriver;
  compatibility(): Promise<Pick<Compatibility, "min_version"> | null>;
  /** OS shutdown is under way: never bypassed, even by Stop and update. */
  shutdown?(): boolean;
  /** Interruptible active work (Dictate, Compose, recording, Device work, self-hosting). */
  busy(): boolean;
  /** Stops active work so an explicit Stop and update can proceed. */
  stopWork?(): Promise<void>;
  /** Whether packaged macOS Atlas must move to /Applications before installing updates. */
  moveRequired?(): boolean;
  /** A version that couldn't start on this computer (startups.ts): never installed on its own
   * again, only when the user chooses it. */
  couldNotStart?: string | null;
  prepare(): Promise<void>;
  receipt: { read(): UpdateReceipt | null; write(value: UpdateReceipt | null): void };
  publish(state: UpdateState): void;
}

export function withoutUpdater(current: string): UpdateState {
  return {
    current,
    latest: null,
    available: false,
    tooOld: false,
    tooOldBecause: null,
    checks: false,
    canUpdate: false,
    phase: "idle",
    channel: "stable",
    progress: null,
    error: null,
    minVersion: null,
    currentBuild: null,
    targetBuild: null,
    latestNotes: null,
    currentNotes: null,
    justUpdated: false,
    moveRequired: false,
  };
}

/** One transaction at a time. A preparation failure leaves Atlas running and retryable. Every
 * phase change is a move `shared/update-phase.ts` declares; any other is refused as a failure. */
export function createUpdater(ports: UpdaterPorts) {
  return new DesktopUpdater(ports);
}

class RefusedMove extends Error {
  constructor() {
    super("The update could not finish. Try again.");
  }
}

type WaitOutcome = "ready" | "timed-out" | "shutdown" | "interrupted";

class DesktopUpdater {
  private value: UpdateState;
  private target: DesktopTarget | null = null;
  private checking: Promise<void> | null = null;
  private recheck: Promise<void> | null = null;
  private recoveryError: string | null = null;
  private belowMinimum = false;
  private waitCancel: ((reason: "interrupted" | "shutdown") => void) | null = null;

  constructor(private readonly ports: UpdaterPorts) {
    this.value = {
      ...withoutUpdater(ports.current),
      checks: !!ports.driver,
      canUpdate: !!ports.driver,
      phase: "idle",
      channel: ports.channel?.current ?? "stable",
      currentBuild: ports.build,
      currentNotes: ports.notes ?? null,
      moveRequired: ports.moveRequired?.() ?? false,
    };
    const receipt = ports.receipt.read();
    if (!receipt) return;
    if (receipt.version === ports.current && receipt.commit === ports.build) {
      ports.receipt.write(null);
      this.value.justUpdated = true;
    } else {
      this.recoveryError =
        "The update did not finish. Atlas is still on the previous build. Try again.";
      this.fail(this.recoveryError);
    }
  }

  state = () => ({ ...this.value, moveRequired: this.isMoveRequired() });

  abortWaitForShutdown = (): void => {
    this.waitCancel?.("shutdown");
  };

  setChannel = async (channel: ReleaseChannel): Promise<UpdateState> => {
    if (this.inFlight() || this.value.phase === "downloading") return this.state();
    if (this.value.channel !== channel) {
      this.ports.channel?.onChange(channel);
      this.target = null;
      this.update({
        channel,
        latest: null,
        available: false,
        targetBuild: null,
        latestNotes: null,
        progress: null,
        error: null,
        phase: "idle",
      });
    }
    await this.check();
    return this.state();
  };

  check = async () => {
    if (this.inFlight()) return;
    if (this.checking) return this.checking;
    this.checking = this.download();
    try {
      await this.checking;
    } finally {
      this.checking = null;
    }
  };

  private async download() {
    const staged = this.value.phase === "ready" ? this.target : null;
    let rechecked = () => {};
    if (staged)
      this.recheck = new Promise<void>((resolve) => {
        rechecked = resolve;
      });
    try {
      await this.lookFor(staged, rechecked);
    } finally {
      this.recheck = null;
      rechecked();
    }
  }

  private async lookFor(staged: DesktopTarget | null, rechecked: () => void) {
    this.update({
      ...(!staged && { phase: "checking" }),
      error: this.recoveryError,
      moveRequired: this.isMoveRequired(),
    });
    const compatibility = await this.ports.compatibility().catch(() => null);
    if (compatibility) {
      this.belowMinimum = versionLess(this.ports.current, compatibility.min_version);
      this.update({ minVersion: compatibility.min_version, ...this.required() });
    }
    if (!this.ports.driver) {
      this.update({ phase: "idle" });
      return;
    }
    try {
      const found = await this.ports.driver.check().catch(cantGetUpdate);
      if (!isDesktopVersion(found.version) || !/^[0-9a-f]{40}$/.test(found.commit))
        throw new Error("The release is missing a valid version or build identity.");
      this.target =
        found.available && versionLess(this.ports.current, found.version) ? found : null;
      this.update({
        latest: found.version,
        available: !!this.target,
        targetBuild: found.commit,
        latestNotes: this.target?.notes ?? null,
        progress: null,
        ...this.required(),
      });
      if (!this.target) {
        this.update({ phase: "idle" });
        return;
      }
      const same = staged?.version === found.version && staged.commit === found.commit;
      if (same) {
        this.update({ phase: "ready", progress: 100, error: this.recoveryError });
        return;
      }
      rechecked();
      this.update({ phase: "downloading" });
      await this.ports.driver
        .download(this.target, (progress) => this.update({ progress }))
        .catch(cantGetUpdate);
      this.update({ phase: "ready", progress: 100 });
    } catch (error) {
      const target = this.target;
      if (staged && target?.version === staged.version && target.commit === staged.commit) {
        this.update({ phase: "ready", progress: 100, error: this.recoveryError });
        return;
      }
      this.fail(error);
    }
  }

  /** Whether `install` would hand the staged build over now, waiting on nothing: it is ready and
   * no check is under way asking after it. Quit installs only then (`update-quit.ts`). */
  installable = (): boolean =>
    !!this.ports.driver &&
    !!this.target &&
    !this.checking &&
    !this.isMoveRequired() &&
    this.value.phase === "ready";

  /** The user's own Update: Restart to update, Settings, the tray. Waits up to waitMs while active
   * work finishes, unless shutdown is under way. */
  install = (relaunch = true): Promise<string | null> =>
    this.run({
      relaunch,
      shutdown: () => this.ports.shutdown?.() ?? false,
      busy: this.ports.busy,
      waitMs: this.ports.waitMs ?? DEFAULT_WAIT_MS,
    });

  /** User-chosen Stop and update: cancels any wait loop, stops active work, and installs now.
   * Never bypasses OS shutdown. */
  stopAndInstall = async (relaunch = true): Promise<string | null> => {
    if (this.recheck) await this.recheck;
    if (this.installing()) return "An update is already installing.";
    const driver = this.ports.driver;
    if (!driver) return CANT_INSTALL;
    if (this.isMoveRequired()) return MOVE_REQUIRED_ERROR;
    const shutdown = () => this.ports.shutdown?.() ?? false;
    if (shutdown()) {
      this.waitCancel?.("shutdown");
      return SHUTDOWN_ERROR;
    }
    const wasWaiting = this.value.phase === "waiting";
    if ((!wasWaiting && this.value.phase !== "ready") || !this.target)
      return "The update is not ready. Wait for the download, or check again.";
    this.waitCancel?.("interrupted");
    try {
      if (wasWaiting || this.ports.busy()) await this.ports.stopWork?.();
    } catch (error) {
      this.fail(error);
      return this.value.error ?? "Active work could not be stopped.";
    }
    if (shutdown()) {
      if (this.value.phase === "waiting") this.update({ phase: "ready", error: null });
      return SHUTDOWN_ERROR;
    }
    return this.handoff({ relaunch, driver, shutdown, busy: () => false });
  };

  heldBack = (): boolean =>
    this.value.phase === "ready" &&
    !!this.target &&
    this.target.version === (this.ports.couldNotStart ?? null);

  /** An install Atlas starts on its own (an ordinary quit, while the user is away, a reopen):
   * never of a version that couldn't start here, never waits, and never stops active work. */
  installOnItsOwn = (relaunch: boolean): Promise<string | null> =>
    this.heldBack()
      ? Promise.resolve(
          `Atlas ${this.target?.version ?? ""} couldn't start on this computer, so it isn't installed on its own.`,
        )
      : this.run({
          relaunch,
          shutdown: () => this.ports.shutdown?.() ?? false,
          busy: this.ports.busy,
          waitMs: 0,
        });

  /** The could-not-start window's Update: Dictate, Compose and Device work can't be under way
   * while Atlas can't start, whatever the keys' unset check says. */
  installAtFailedStart = (): Promise<string | null> =>
    this.run({
      relaunch: true,
      shutdown: () => this.ports.shutdown?.() ?? false,
      busy: () => false,
      waitMs: 0,
    });

  private run = async ({
    relaunch,
    shutdown,
    busy,
    waitMs,
  }: {
    relaunch: boolean;
    shutdown: () => boolean;
    busy: () => boolean;
    waitMs: number;
  }): Promise<string | null> => {
    if (this.recheck) await this.recheck;
    if (this.installing()) return "An update is already installing.";
    if (this.value.phase === "waiting") return "Waiting for active work to finish.";
    const driver = this.ports.driver;
    if (!driver) return CANT_INSTALL;
    if (this.isMoveRequired()) return MOVE_REQUIRED_ERROR;
    if (this.value.phase !== "ready" || !this.target)
      return "The update is not ready. Wait for the download, or check again.";
    if (shutdown()) return SHUTDOWN_ERROR;
    if (busy()) {
      if (waitMs <= 0) return BUSY_ERROR;
      const outcome = await this.waitForIdle(waitMs, shutdown, busy);
      if (outcome === "interrupted") return null;
      if (outcome === "shutdown") {
        this.update({ phase: "ready", error: null });
        return SHUTDOWN_ERROR;
      }
      if (outcome === "timed-out") {
        this.update({ phase: "ready", error: null });
        return WAIT_TIMED_OUT;
      }
    }
    return this.handoff({ relaunch, driver, shutdown, busy });
  };

  private waitForIdle(
    waitMs: number,
    shutdown: () => boolean,
    busy: () => boolean,
  ): Promise<WaitOutcome> {
    const pollMs = Math.max(1, this.ports.pollMs ?? DEFAULT_POLL_MS);
    this.update({ phase: "waiting", error: null });
    return new Promise<WaitOutcome>((resolve) => {
      let elapsed = 0;
      let timer: ReturnType<typeof setTimeout> | undefined;
      const done = (outcome: WaitOutcome) => {
        if (timer !== undefined) clearTimeout(timer);
        if (this.waitCancel === cancel) this.waitCancel = null;
        resolve(outcome);
      };
      const cancel = (reason: "interrupted" | "shutdown") => done(reason);
      this.waitCancel = cancel;
      const schedule = () => {
        const step = Math.min(pollMs, Math.max(1, waitMs - elapsed));
        timer = setTimeout(() => {
          elapsed += step;
          if (shutdown()) {
            done("shutdown");
            return;
          }
          if (!busy()) {
            done("ready");
            return;
          }
          if (elapsed >= waitMs) {
            done("timed-out");
            return;
          }
          schedule();
        }, step);
      };
      schedule();
    });
  }

  private async handoff({
    relaunch,
    driver,
    shutdown,
    busy,
  }: {
    relaunch: boolean;
    driver: UpdateDriver;
    shutdown: () => boolean;
    busy: () => boolean;
  }): Promise<string | null> {
    if (!this.target) return "The update is not ready. Wait for the download, or check again.";
    try {
      this.recoveryError = null;
      this.update({ phase: "verifying", error: null });
      await this.ports.prepare();
      if (shutdown()) throw new Error(SHUTDOWN_ERROR);
      if (busy())
        throw new Error("Atlas cannot start the update while work or shutdown is in progress.");
      await driver.prepare();
      if (shutdown()) throw new Error(SHUTDOWN_ERROR);
      if (busy()) throw new Error(BUSY_ERROR);
      this.ports.receipt.write({ version: this.target.version, commit: this.target.commit });
      this.update({ phase: "installing" });
      driver.install(relaunch);
      return null;
    } catch (error) {
      this.fail(error);
      try {
        this.ports.receipt.write(null);
      } catch {
        /* The original preparation failure stays visible. */
      }
      return this.value.error ?? "The update could not start.";
    }
  }

  private isMoveRequired(): boolean {
    return this.ports.moveRequired?.() ?? false;
  }

  private required(): Pick<UpdateState, "tooOld" | "tooOldBecause"> {
    const because = this.belowMinimum ? "minimum" : this.target && this.pastMaxAge() ? "age" : null;
    return { tooOld: because !== null, tooOldBecause: because };
  }

  private pastMaxAge(): boolean {
    const { builtAt, now = Date.now } = this.ports;
    return builtAt !== null && now() - builtAt >= MAX_BUILD_AGE_DAYS * DAY_MS;
  }

  private installing(): boolean {
    return this.value.phase === "verifying" || this.value.phase === "installing";
  }

  private inFlight(): boolean {
    return this.value.phase === "waiting" || this.installing();
  }

  fail = (error: unknown) => {
    if (error instanceof RefusedMove && this.value.phase === "failed") return;
    this.update({ phase: "failed", error: error instanceof Error ? error.message : String(error) });
  };

  private update(next: Partial<UpdateState>) {
    const { phase = this.value.phase } = next;
    if (!canMove(this.value.phase, phase)) throw new RefusedMove();
    this.value = {
      ...this.value,
      ...next,
      moveRequired: next.moveRequired ?? this.isMoveRequired(),
    };
    this.ports.publish({ ...this.value });
  }
}

/** What the user reads when the updater itself fails (no feed, offline, a file missing): its own
 * words name files and codes, and stay in the log the updater writes. */
export const CANT_GET_UPDATE = "Atlas couldn't check for an update. It tries again on its own.";

function cantGetUpdate(error: unknown): never {
  throw new Error(CANT_GET_UPDATE, { cause: error });
}

/** Desktop releases compare by SemVer (`0.1.13-nightly.1 < 0.1.13-nightly.2 < 0.1.13`). */
export function versionLess(current: string, minimum: string): boolean {
  return compareVersions(current, minimum) < 0;
}
