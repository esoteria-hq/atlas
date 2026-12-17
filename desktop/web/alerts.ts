// The website's notifications: the browser's own, while Atlas's tab is open but not in front (in
// front, the window says it as a toast instead), asked for once from the rep's click in Settings.
// Each carries its notice's id as its tag, so two tabs of one browser show it once.
import type { NotificationTarget, TaskNotification } from "../src/contract/generated";
import type { AtlasBridge, BrowserAlertsBridge } from "../src/preload/bridge";
import type { NotificationDismissFilter } from "../src/preload/edges/alerts";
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
  const active = new Map<string, { alert: Notification; notice: TaskNotification }>();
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
      active.set(notice.id, { alert, notice });
      alert.onclose = () => {
        active.delete(notice.id);
      };
      alert.onclick = () => {
        active.delete(notice.id);
        window.focus();
        for (const listener of listeners) listener(notice);
        alert.close();
      };
      return true;
    },
    dismiss: (filter: NotificationDismissFilter) => {
      const ids = new Set(filter.ids ?? []);
      const sessionIds = new Set(filter.sessionIds ?? []);
      const cardIds = new Set(filter.cardIds ?? []);
      const executionIds = new Set(filter.executionIds ?? []);
      if (ids.size === 0 && sessionIds.size === 0 && cardIds.size === 0 && executionIds.size === 0)
        return;
      for (const [id, entry] of [...active.entries()]) {
        const matched =
          ids.has(id) ||
          sessionIds.has(entry.notice.session_id) ||
          (entry.notice.card_id != null && cardIds.has(entry.notice.card_id)) ||
          (entry.notice.execution_id != null && executionIds.has(entry.notice.execution_id));
        if (!matched) continue;
        active.delete(id);
        entry.alert.close();
      }
    },
    onOpen: (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
  };
}
