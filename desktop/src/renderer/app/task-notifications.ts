// Delivers notifications without repeating them after a reconnect or on another device.
import type { NotificationTarget } from "../../contract/generated";
import type { EngineClient } from "../api";
import { onNotificationDismissed } from "../api/sync";
import type { Navigator } from "../store/nav";
import { toast } from "../components/toast";
import { displayedExecutions } from "../store/displayed-executions";
import { NEEDS } from "../../shared/notification-words";
import { oneTimer } from "../lib/timers";
import { show } from "../store/voice";

/** The window claims its notifications this long after it opens, then this often. */
const FIRST_CLAIM_MS = 1_000;
export const CLAIM_EVERY_MS = 5_000;

export function taskNotifications(engine: EngineClient, navigator: Navigator): () => void {
  const openChat = (target: NotificationTarget) => {
    if (target.card_id) show(target.card_id);
    navigator.go("session", { id: target.session_id });
  };
  const open = (target: NotificationTarget) =>
    target.execution_id
      ? navigator.go("approvals", {
          id: target.execution_id,
          ...(target.card_id ? { tab: target.card_id } : {}),
        })
      : target.document_id
        ? navigator.go("documents", { id: target.document_id })
        : target.meeting_id
          ? navigator.go("meeting", { id: target.meeting_id, tab: "task" })
          : target.person_id
            ? navigator.go("person", { id: target.person_id })
            : openChat(target);
  const unsubscribe = window.atlas.alerts.onOpen(open);
  const offDismissed = onNotificationDismissed(engine, (payload) => {
    window.atlas.alerts.dismiss?.({
      ids: payload.notification_ids,
      sessionIds: payload.session_ids,
      cardIds: payload.card_ids,
      executionIds: payload.execution_ids,
    });
  });
  const offApprovalUpdate = engine.on("approval.update", ({ payload: { card } }) => {
    if (card.status !== "pending") {
      window.atlas.alerts.dismiss?.({ cardIds: [card.id] });
    }
  });
  let stopped = false;
  const timer = oneTimer();
  const seen = new Set<string>();
  async function poll() {
    try {
      if (engine.state !== "open") return;
      const device = await window.atlas.alerts.deviceId();
      const nav = navigator.$nav.get();
      const viewing = document.hasFocus() && nav.section === "session" ? nav.id : null;
      const { notifications } = await engine.request("notification.claim", {
        device_id: device,
        viewing_session_id: viewing,
        viewing_document_id: document.hasFocus() && nav.section === "documents" ? nav.id : null,
        viewing_execution_id: document.hasFocus() && nav.section === "approvals" ? nav.id : null,
        viewing_execution_ids: document.hasFocus() ? displayedExecutions().slice(0, 200) : [],
        viewing_meeting_id: document.hasFocus() && nav.section === "meeting" ? nav.id : null,
        viewing_person_id: document.hasFocus() && nav.section === "person" ? nav.id : null,
      });
      if (stopped) return;
      const acked: string[] = [];
      for (const notice of notifications) {
        if (!seen.has(notice.id)) {
          const displayed = await window.atlas.alerts.show(notice);
          if (!displayed)
            toast(`${NEEDS[notice.kind]}: ${notice.heading}`, {
              action: {
                label: "Open",
                onClick: () => open(notice),
              },
            });
          seen.add(notice.id);
        }
        acked.push(notice.id);
      }
      if (acked.length > 0 && !stopped)
        await engine.once("notification.ack", { device_id: device, ids: acked });
    } catch {
      // The durable queue waits for the connection to return.
    } finally {
      if (!stopped) timer.start(CLAIM_EVERY_MS, () => void poll());
    }
  }
  timer.start(FIRST_CLAIM_MS, () => void poll());
  return () => {
    unsubscribe();
    offDismissed();
    offApprovalUpdate();
    stopped = true;
    timer.cancel();
  };
}
