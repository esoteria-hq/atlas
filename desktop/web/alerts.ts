// The website's notifications: the browser's own, while Atlas's tab is open but not in front (in
// front, the window says it as a toast instead), asked for once from the rep's click in Settings.
// Each carries its notice's id as its tag, so two tabs of one browser show it once.
import type { NotificationTarget, TaskNotification } from "../src/contract/generated";
import type { AtlasBridge, BrowserAlertsBridge } from "../src/preload/bridge";
import { NEEDS } from "../src/shared/notification-words";

const HEADING_CHARS = 140;

export function browserAlerts(): BrowserAlertsBridge {
  return {
    state: () =>
      !("Notification" in window)
        ? "unsupported"
        : Notification.permission === "default"
          ? "prompt"
          : Notification.permission,
    ask: async () => {
      if (!("Notification" in window)) return "unsupported";
      const answer = await Notification.requestPermission();
      return answer === "default" ? "prompt" : answer;
    },
  };
}

/** `alerts` as the browser shows them; `deviceId` is this browser's. */
export function webAlerts(deviceId: () => Promise<string>): AtlasBridge["alerts"] {
  const listeners = new Set<(target: NotificationTarget) => void>();
  return {
    deviceId,
    show: async (notice: TaskNotification) => {
      if (
        !("Notification" in window) ||
        Notification.permission !== "granted" ||
        document.visibilityState === "visible" ||
        !Object.hasOwn(NEEDS, notice.kind)
      )
        return false;
      const heading = notice.heading.trim();
      const alert = new Notification(NEEDS[notice.kind], {
        body: heading.length > HEADING_CHARS ? heading.slice(0, HEADING_CHARS - 1) + "…" : heading,
        tag: notice.id,
      });
      alert.onclick = () => {
        window.focus();
        for (const listener of listeners) listener(notice);
        alert.close();
      };
      return true;
    },
    onOpen: (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
  };
}
