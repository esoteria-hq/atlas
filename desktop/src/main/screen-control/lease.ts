// Foreground full-desktop lease manager: holds one active time-bounded lease per task, refuses
// overlapping leases, auto-expires on TTL or disconnect, and supports suspend/resume.
import type {
  DeviceMethods,
  ScreenAbortReason,
  ScreenLeaseEndParams,
  ScreenLeaseEndedResult,
  ScreenLeaseResumeParams,
  ScreenLeaseStartParams,
  ScreenLeaseStateResult,
  ScreenLeaseSuspendParams,
} from "../../contract/generated";
import { type DeviceHandlers, DeviceRefused } from "../device/asks";

export type ScreenLeaseMethod = Extract<
  keyof DeviceMethods,
  "screen.lease_start" | "screen.lease_suspend" | "screen.lease_resume" | "screen.lease_end"
>;

export interface ScreenLease {
  leaseId: string;
  taskId: string;
  startedAt: number;
  expiresAt: number;
  suspended: boolean;
  summary?: string;
}

/** What the latest look on a lease saw. `helperChecks`: the helper compares the screen itself. */
export interface ScreenObservation {
  id: string;
  helperChecks: boolean;
  /** The front app's pid when the helper can't compare; null when no app was in front. */
  frontPid: number | null;
}

interface ScreenLeaseManagerPorts {
  now?: () => number;
  onStateChange?: (lease: ScreenLease | null) => void;
  onAbort?: (leaseId: string, reason: ScreenAbortReason) => void;
}

const DEFAULT_TTL_S = 600;
const MAX_ABORTED_HISTORY = 64;

export class ScreenLeaseManager {
  private current: ScreenLease | null = null;
  private latest: { leaseId: string; seen: ScreenObservation } | null = null;
  private expiryTimer: ReturnType<typeof setTimeout> | undefined;
  private readonly aborted = new Map<string, ScreenAbortReason>();
  private readonly now: () => number;

  constructor(private readonly ports: ScreenLeaseManagerPorts = {}) {
    this.now = ports.now ?? Date.now;
  }

  /** Whether an approved, non-expired, non-suspended lease is active right now. */
  isActive(): boolean {
    const lease = this.currentLease();
    return lease !== null && !lease.suspended;
  }

  /** Whether a non-expired lease exists (active or suspended). */
  hasLease(): boolean {
    return this.currentLease() !== null;
  }

  /** The active or suspended lease, or null if none is live (auto-expiring past TTL). */
  currentLease(): ScreenLease | null {
    if (!this.current) return null;
    if (this.now() >= this.current.expiresAt) {
      this.abort("expired");
      return null;
    }
    return { ...this.current };
  }

  /** Why `leaseId` was previously aborted, if it was. */
  abortedReason(leaseId: string): ScreenAbortReason | undefined {
    return this.aborted.get(leaseId);
  }

  start(params: ScreenLeaseStartParams): ScreenLeaseStateResult {
    const existing = this.currentLease();
    if (existing !== null) {
      throw new DeviceRefused(
        "locked",
        "Another full-screen control session is already active on this computer.",
      );
    }
    const startedAt = this.now();
    const ttlSeconds = params.ttl_seconds ?? DEFAULT_TTL_S;
    const ttlMs = Math.max(1_000, ttlSeconds * 1_000);
    const lease: ScreenLease = {
      leaseId: params.lease_id,
      taskId: params.task_id,
      startedAt,
      expiresAt: startedAt + ttlMs,
      suspended: false,
      ...(params.summary ? { summary: params.summary } : {}),
    };
    this.current = lease;
    this.scheduleExpiry(ttlMs);
    this.ports.onStateChange?.({ ...lease });
    return {
      lease_id: lease.leaseId,
      active: true,
      suspended: false,
      expires_at: lease.expiresAt / 1_000,
    };
  }

  suspend(params: ScreenLeaseSuspendParams): ScreenLeaseStateResult {
    const lease = this.requireLive(params.lease_id);
    if (!lease.suspended) {
      lease.suspended = true;
      this.ports.onStateChange?.({ ...lease });
    }
    return {
      lease_id: lease.leaseId,
      active: true,
      suspended: true,
      expires_at: lease.expiresAt / 1_000,
    };
  }

  resume(params: ScreenLeaseResumeParams): ScreenLeaseStateResult {
    const lease = this.requireLive(params.lease_id);
    if (lease.suspended) {
      this.current = { ...lease, suspended: false };
      this.ports.onStateChange?.({ ...this.current });
    }
    return {
      lease_id: lease.leaseId,
      active: true,
      suspended: false,
      expires_at: lease.expiresAt / 1_000,
    };
  }

  end(params: ScreenLeaseEndParams): ScreenLeaseEndedResult {
    const lease = this.currentLease();
    if (lease && lease.leaseId === params.lease_id) {
      this.clearTimer();
      this.current = null;
      this.ports.onStateChange?.(null);
    }
    return { lease_id: params.lease_id, ended: true };
  }

  /** Immediately revoke the active lease, clearing timers and overlays and notifying the engine. */
  abort(reason: ScreenAbortReason): boolean {
    if (!this.current) return false;
    const leaseId = this.current.leaseId;
    this.clearTimer();
    this.current = null;
    this.rememberAborted(leaseId, reason);
    this.ports.onStateChange?.(null);
    this.ports.onAbort?.(leaseId, reason);
    return true;
  }

  /** Recheck after asynchronous work: a pause meanwhile stops what was under way. A look taken
   * before a pause still counts, as an approved click is the one the user saw on its card; the
   * helper compares the screen with it before anything is sent. */
  checkpoint(leaseId: string): () => void {
    this.validateActive(leaseId);
    const active = this.current;
    return () => {
      this.validateActive(leaseId);
      if (this.current !== active)
        throw new DeviceRefused(
          "lease_expired",
          "Screen control changed. Look again before acting.",
        );
    };
  }

  /** Keep only the newest look: null as one starts, so a failed look leaves none to act on. */
  observe(leaseId: string, seen: ScreenObservation | null): void {
    this.latest = seen && { leaseId, seen };
  }

  /** The look `observationId` names, when it is the newest on this lease. */
  observed(leaseId: string, observationId: string): ScreenObservation | null {
    const latest = this.latest;
    return latest?.leaseId === leaseId && latest.seen.id === observationId ? latest.seen : null;
  }

  /** Enforce an active (non-suspended, non-expired, non-aborted) lease for foreground actions. */
  validateActive(leaseId: string): ScreenLease {
    const lease = this.requireLive(leaseId);
    if (lease.suspended) {
      throw new DeviceRefused(
        "lease_expired",
        "Full-screen control is paused while an approval card waits for the user.",
      );
    }
    return { ...lease };
  }

  handlers(): Pick<DeviceHandlers, ScreenLeaseMethod> {
    return {
      "screen.lease_start": async (params) => this.start(params),
      "screen.lease_suspend": async (params) => this.suspend(params),
      "screen.lease_resume": async (params) => this.resume(params),
      "screen.lease_end": async (params) => this.end(params),
    };
  }

  private requireLive(leaseId: string): ScreenLease {
    const abortedReason = this.aborted.get(leaseId);
    if (abortedReason) {
      throw new DeviceRefused(
        abortedReason === "expired" ? "lease_expired" : "user_aborted",
        abortedReason === "expired"
          ? "The full-screen control lease expired."
          : `Full-screen control was aborted (${abortedReason}).`,
      );
    }
    const live = this.currentLease();
    if (!live || live.leaseId !== leaseId || !this.current) {
      throw new DeviceRefused(
        "lease_expired",
        "No active full-screen control lease matches that token.",
      );
    }
    return this.current;
  }

  private scheduleExpiry(ttlMs: number): void {
    this.clearTimer();
    this.expiryTimer = setTimeout(() => {
      this.expiryTimer = undefined;
      this.abort("expired");
    }, ttlMs);
  }

  private clearTimer(): void {
    if (this.expiryTimer !== undefined) {
      clearTimeout(this.expiryTimer);
      this.expiryTimer = undefined;
    }
  }

  private rememberAborted(leaseId: string, reason: ScreenAbortReason): void {
    this.aborted.set(leaseId, reason);
    while (this.aborted.size > MAX_ABORTED_HISTORY) {
      const oldest = this.aborted.keys().next().value;
      if (oldest === undefined) break;
      this.aborted.delete(oldest);
    }
  }
}
