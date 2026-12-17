// window.atlas.alerts: Atlas's notifications on this computer and what needs the user. Main
// answers in main/task-alerts.ts.
import type { NotificationTarget, TaskNotification } from "../../contract/generated";
import type { NeedsAct, NeedsSummary } from "../../shared/needs-summary";
import { edge, event, invoke, send } from "../edge";

export interface NotificationDismissFilter {
  ids?: string[];
  sessionIds?: string[];
  cardIds?: string[];
  executionIds?: string[];
}

declare module "../bridge" {
  interface AtlasBridge {
    alerts: {
      deviceId(): Promise<string>;
      /** False when this computer can't show it: the window says it instead. Only what holds
       * Atlas's work up rings (Needs you's Now). */
      show(notice: TaskNotification): Promise<boolean>;
      /** Close active OS or browser notifications matching any of the given ids. */
      dismiss?(filter: NotificationDismissFilter): void;
      onOpen(listener: (target: NotificationTarget) => void): () => void;
      /** What needs the user, for the Dock's badge and the menu bar; the desktop app's alone. */
      publishNeeds?(summary: NeedsSummary): void;
      /** A yes or Not now from the menu bar or a notification, for the window to carry out. */
      onNeedsAct?(listener: (act: NeedsAct) => void): () => void;
    };
  }
}

export const alertsEdge = edge("alerts", {
  deviceId: invoke("atlas:alert-device"),
  show: invoke("atlas:task-alert", 1),
  dismiss: send("atlas:task-dismiss", 1),
  onOpen: event("atlas:task-open"),
  publishNeeds: send("atlas:needs", 1),
  onNeedsAct: event("atlas:needs-act"),
});
