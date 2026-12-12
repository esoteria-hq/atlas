// Pure state machine and layout geometry for the floating macOS drag-to-allow permission coach.
import type { GrantKey, GrantStates } from "../../preload/bridge";
import {
  type CoachAction,
  type CoachGrantKey,
  type CoachStep,
  type CoachView,
  isCoachGrantKey,
} from "../../preload/permission-coach";

export interface Rect {
  x: number;
  y: number;
  width: number;
  height: number;
}

interface Size {
  width: number;
  height: number;
}

export const COACH_SIZE: Size = { width: 344, height: 158 };

const POLL_MS = 650;
const FLASH_ADVANCE_MS = 700;
const FINISH_HOLD_MS = 850;
const SYSTEM_SETTINGS_SIDEBAR_PX = 215;
const EDGE_MARGIN_PX = 16;
const FALLBACK_BOTTOM_MARGIN_PX = 32;

const STEPS: Record<CoachGrantKey, Omit<CoachStep, "key">> = {
  accessibility: {
    title: "Accessibility",
    why: "Writes drafts and reads your active window",
    reopens: false,
  },
  input_monitoring: {
    title: "Input Monitoring",
    why: "Listens for fn in any app",
    reopens: false,
  },
  screen_recording: {
    title: "Screen Recording",
    why: "Sees your active window when you talk to Atlas",
    reopens: false,
  },
  full_disk_access: {
    title: "Full Disk Access",
    why: "Reads Messages and app data · click Quit & Reopen",
    reopens: true,
  },
};

function coachStepFor(key: CoachGrantKey): CoachStep {
  return { key, ...STEPS[key] };
}

/** Places the floating pill centered over System Settings' right-hand Privacy & Security list pane
 * near its bottom edge, clamped inside the display work area. Falls back to bottom-center when
 * System Settings is not yet visible on screen. */
export function computeCoachBounds(
  settingsWindow: Rect | null,
  workArea: Rect,
  size: Size = COACH_SIZE,
): Rect {
  const clamp = (value: number, min: number, max: number) =>
    Math.round(Math.min(Math.max(value, min), Math.max(min, max)));
  const minX = workArea.x + EDGE_MARGIN_PX;
  const maxX = workArea.x + workArea.width - size.width - EDGE_MARGIN_PX;
  const minY = workArea.y + EDGE_MARGIN_PX;
  const maxY = workArea.y + workArea.height - size.height - EDGE_MARGIN_PX;

  if (!settingsWindow || settingsWindow.width < 320 || settingsWindow.height < 260) {
    return {
      x: clamp(workArea.x + (workArea.width - size.width) / 2, minX, maxX),
      y: clamp(workArea.y + workArea.height - size.height - FALLBACK_BOTTOM_MARGIN_PX, minY, maxY),
      width: size.width,
      height: size.height,
    };
  }

  const sidebar = Math.min(SYSTEM_SETTINGS_SIDEBAR_PX, settingsWindow.width * 0.35);
  const listLeft = settingsWindow.x + sidebar;
  const listWidth = settingsWindow.width - sidebar;
  const desiredX = listLeft + (listWidth - size.width) / 2;
  const desiredY = settingsWindow.y + settingsWindow.height - size.height - EDGE_MARGIN_PX;

  return {
    x: clamp(desiredX, minX, maxX),
    y: clamp(desiredY, minY, maxY),
    width: size.width,
    height: size.height,
  };
}

export interface PermissionCoachPorts {
  platform: string;
  appName: string;
  canDrag(): boolean;
  readGrants(keys: readonly GrantKey[]): Promise<GrantStates>;
  openPane(key: CoachGrantKey): Promise<void>;
  show(view: CoachView): void;
  hide(): void;
  position(): Promise<void>;
  focusMainWindow(): void;
  reopen(): void;
  setTimeout(fn: () => void, ms: number): () => void;
}

export interface PermissionCoachController {
  start(keys: readonly GrantKey[]): Promise<void>;
  act(action: CoachAction): Promise<void>;
  stop(): void;
  currentView(): CoachView | null;
}

export function createPermissionCoach(ports: PermissionCoachPorts): PermissionCoachController {
  let runId = 0;
  let steps: CoachStep[] = [];
  let index = 0;
  let granted: CoachGrantKey[] = [];
  let justGranted: CoachGrantKey | null = null;
  let completed = false;
  let visible = false;
  let cancelTimer: (() => void) | null = null;

  const clearTimer = () => {
    cancelTimer?.();
    cancelTimer = null;
  };

  const view = (): CoachView => ({
    visible,
    steps,
    index,
    granted: [...granted],
    justGranted,
    completed,
    appName: ports.appName,
    canDrag: ports.canDrag(),
  });

  const emit = () => {
    if (visible) ports.show(view());
  };

  const stop = () => {
    runId += 1;
    clearTimer();
    if (!visible) return;
    visible = false;
    steps = [];
    index = 0;
    granted = [];
    justGranted = null;
    completed = false;
    ports.hide();
  };

  const schedule = (myRun: number, ms: number, fn: () => void) => {
    clearTimer();
    cancelTimer = ports.setTimeout(() => {
      cancelTimer = null;
      if (myRun !== runId || !visible) return;
      fn();
    }, ms);
  };

  const openStep = async (myRun: number, nextIndex: number) => {
    index = nextIndex;
    justGranted = null;
    completed = false;
    const step = steps[index];
    if (!step) {
      stop();
      return;
    }
    emit();
    await ports.openPane(step.key);
    if (myRun !== runId || !visible) return;
    await ports.position();
    if (myRun !== runId || !visible) return;
    schedulePoll(myRun);
  };

  const schedulePoll = (myRun: number) => {
    schedule(myRun, POLL_MS, () => {
      void poll(myRun);
    });
  };

  const poll = async (myRun: number) => {
    const step = steps[index];
    if (!step || myRun !== runId || !visible) return;
    await ports.position();
    if (myRun !== runId || !visible) return;
    const states = await ports.readGrants([step.key]).catch(() => null);
    if (myRun !== runId || !visible) return;
    if (states?.[step.key] === "granted") {
      if (!granted.includes(step.key)) granted = [...granted, step.key];
      justGranted = step.key;
      const isLast = index >= steps.length - 1;
      completed = isLast;
      emit();
      if (isLast) {
        schedule(myRun, FINISH_HOLD_MS, () => {
          stop();
          ports.focusMainWindow();
        });
      } else {
        schedule(myRun, FLASH_ADVANCE_MS, () => {
          void openStep(myRun, index + 1);
        });
      }
      return;
    }
    schedulePoll(myRun);
  };

  return {
    async start(rawKeys: readonly GrantKey[]) {
      if (ports.platform !== "darwin") return;
      const requested = Array.from(new Set(rawKeys.filter(isCoachGrantKey)));
      if (requested.length === 0) return;

      const myRun = ++runId;
      clearTimer();

      const now = await ports.readGrants(requested).catch(() => null);
      if (myRun !== runId) return;

      const pending = requested.filter((key) => now?.[key] !== "granted");
      if (pending.length === 0) {
        if (visible) stop();
        return;
      }

      steps = pending.map(coachStepFor);
      granted = [];
      justGranted = null;
      completed = false;
      visible = true;
      await openStep(myRun, 0);
    },

    async act(action: CoachAction) {
      if (!visible) return;
      const myRun = runId;
      switch (action.kind) {
        case "dismiss":
          stop();
          return;
        case "reopen":
          stop();
          ports.reopen();
          return;
        case "open-pane": {
          const step = steps[index];
          if (step) {
            await ports.openPane(step.key);
            if (myRun === runId && visible) await ports.position();
          }
          return;
        }
        case "next": {
          clearTimer();
          if (index >= steps.length - 1) {
            stop();
            ports.focusMainWindow();
            return;
          }
          await openStep(myRun, index + 1);
          return;
        }
        default: {
          const _exhaustive: never = action;
          return _exhaustive;
        }
      }
    },

    stop,

    currentView: () => (visible ? view() : null),
  };
}
