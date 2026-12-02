// Deliver notifications without repeating them after reconnect or on another Device, each saying
// what its card needs and its heading (an in-window toast when the computer shows none). Clicking
// opens that card: the one card on Approvals (`card_id`, which Approvals brings into view and
// focuses), else the chat or page whose work needs the rep.
import type { NotificationTarget } from "../../contract/generated";
import type { EngineClient } from "../api";
import type { Navigator } from "../store/nav";
import { toast } from "../components/toast";
import { displayedExecutions } from "../store/displayed-executions";
import { NEEDS } from "../../shared/notification-words";
import { oneTimer } from "../lib/timers";
import { show } from "../store/voice";

export function taskNotifications(engine: EngineClient, navigator: Navigator): () => void {
  // The chat's card the notice is about is one the user opened: lit, a spoken yes acts on it.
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
  let stopped = false;
  const timer = oneTimer();
  const seen = new Set<string>();
  async function poll() {
    try {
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
        await engine.once("notification.ack", { device_id: device, ids: [notice.id] });
      }
    } catch {
      // The durable queue waits for the connection to return.
    } finally {
      if (!stopped) timer.start(5000, () => void poll());
    }
  }
  timer.start(1000, () => void poll());
  return () => {
    unsubscribe();
    stopped = true;
    timer.cancel();
  };
}
