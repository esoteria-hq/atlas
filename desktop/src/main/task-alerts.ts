// Notifications on this Device: each shown once (its delivery identity persisted first) and opening
// its card when clicked; none while Atlas's window is in front.
import type { NotificationTarget, TaskNotification } from "../contract/generated";
import { Notification } from "electron";
import { randomUUID } from "node:crypto";
import { readFileSync, writeFileSync, renameSync, mkdirSync } from "node:fs";
import { join } from "node:path";
import { errorCode, isRecord, readJson } from "../shared/narrow";
import { NEEDS } from "../shared/notification-words";
import type { NeedsKeys } from "./needs";
import type { NeedsSummary } from "../shared/needs-summary";
import { alertsEdge, type NotificationDismissFilter } from "../preload/edges/alerts";
import { answer } from "./answer";

const IDENTIFIER = /^[a-zA-Z0-9_-]{1,128}$/;
const HEADING_CHARS = 240;

/** Read and written only once a notification or this Device's id is first asked for, never at
 * launch. `inFront`: whether Atlas's window is the one in use, when a banner would only repeat it. */
export function taskAlerts(
  folder: string,
  openCard: (target: NotificationTarget) => void,
  inFront: () => boolean = () => false,
  /** An everyday card's own yes and Not now, as the notification's keys. */
  keysFor: (cardId: string | null | undefined) => NeedsKeys = () => ({
    title: null,
    words: [],
    press: () => undefined,
  }),
  /** Whether an approval card's notice rings: only a card under Needs you's Now does (a banner
   * and the red number only for what holds Atlas's work up). A question or a
   * fix only the user can make always holds it up, so it always rings. */
  rings: (cardId: string | null | undefined) => boolean | Promise<boolean> = () => true,
) {
  const path = join(folder, "task-alerts.json");
  const active = new Map<string, { alert: Notification; notice: TaskNotification }>();
  let loaded: { device: string; shown: string[]; saved: boolean } | null = null;
  const load = () => {
    if (loaded) return loaded;
    const fresh: { device: string; shown: string[]; saved: boolean } = {
      device: randomUUID(),
      shown: [],
      saved: false,
    };
    let text: string;
    try {
      text = readFileSync(path, "utf8");
    } catch (error) {
      if (errorCode(error) !== "ENOENT") throw error;
      loaded = fresh;
      return loaded;
    }
    const saved = readJson(text);
    if (isRecord(saved) && typeof saved["device"] === "string") {
      fresh.device = saved["device"];
      fresh.saved = true;
      const shown = saved["shown"];
      if (Array.isArray(shown))
        fresh.shown = shown.filter((id): id is string => typeof id === "string");
    }
    loaded = fresh;
    return loaded;
  };
  const save = () => {
    const { device, shown } = load();
    mkdirSync(folder, { recursive: true, mode: 0o700 });
    writeFileSync(path + ".next", JSON.stringify({ device, shown }), { mode: 0o600 });
    renameSync(path + ".next", path);
    load().saved = true;
  };
  return {
    /** This Device's id, kept from its first ask, so the engine knows it after a restart. */
    deviceId: () => {
      const { device, saved } = load();
      if (!saved) save();
      return device;
    },
    /** False, showing nothing, for a notice this Device can't show, or one that doesn't hold
     * Atlas's work up; the window says it instead. */
    show: (notice: TaskNotification): boolean | Promise<boolean> => {
      const target = targetOf(notice);
      if (
        !target ||
        typeof notice.id !== "string" ||
        notice.id.length > 128 ||
        !Object.hasOwn(NEEDS, notice.kind) ||
        typeof notice.heading !== "string" ||
        !notice.heading.trim()
      )
        return false;
      const state = load();
      if (state.shown.includes(notice.id)) return true;
      if (inFront() || !Notification.isSupported()) return false;
      const ring = notice.kind === "approval" ? rings(notice.card_id) : true;
      if (ring === true) return post(notice, target);
      if (ring === false) return false;
      return ring.then((yes) => yes && post(notice, target));
    },
    /** Close active OS notifications matching any id in `filter`; returns how many were closed. */
    dismiss: (filter: NotificationDismissFilter): number => {
      if (!isRecord(filter)) return 0;
      const ids = stringSet(filter.ids);
      const sessionIds = stringSet(filter.sessionIds);
      const cardIds = stringSet(filter.cardIds);
      const executionIds = stringSet(filter.executionIds);
      if (ids.size === 0 && sessionIds.size === 0 && cardIds.size === 0 && executionIds.size === 0)
        return 0;
      let closed = 0;
      for (const [id, entry] of [...active.entries()]) {
        if (!matchesDismiss(entry.notice, id, ids, sessionIds, cardIds, executionIds)) continue;
        active.delete(id);
        try {
          entry.alert.close();
        } catch {
          // Notification may already have been closed by the OS.
        }
        closed += 1;
      }
      return closed;
    },
  };

  function post(notice: TaskNotification, target: NotificationTarget): boolean {
    const state = load();
    if (state.shown.includes(notice.id)) return true;
    if (inFront() || !Notification.isSupported()) return false;
    state.shown = [...state.shown.slice(-9999), notice.id];
    save();
    const keys = notice.kind === "approval" ? keysFor(notice.card_id) : null;
    const heading = (keys?.title ?? notice.heading).trim();
    const alert = new Notification({
      title: NEEDS[notice.kind],
      body: heading.length > HEADING_CHARS ? heading.slice(0, HEADING_CHARS - 1) + "…" : heading,
      ...(keys?.words.length
        ? { actions: keys.words.map((text) => ({ type: "button" as const, text })) }
        : {}),
    });
    active.set(notice.id, { alert, notice });
    alert.on("close", () => {
      active.delete(notice.id);
    });
    alert.on("click", () => {
      active.delete(notice.id);
      openCard(target);
    });
    if (keys?.words.length) alert.on("action", (_event, index) => keys.press(index));
    alert.show();
    return true;
  }
}

function stringSet(values: unknown): Set<string> {
  if (!Array.isArray(values)) return new Set();
  return new Set(
    values.filter((value): value is string => typeof value === "string" && value.length > 0),
  );
}

function matchesDismiss(
  notice: TaskNotification,
  id: string,
  ids: ReadonlySet<string>,
  sessionIds: ReadonlySet<string>,
  cardIds: ReadonlySet<string>,
  executionIds: ReadonlySet<string>,
): boolean {
  if (ids.has(id)) return true;
  if (sessionIds.has(notice.session_id)) return true;
  if (notice.card_id != null && cardIds.has(notice.card_id)) return true;
  if (notice.execution_id != null && executionIds.has(notice.execution_id)) return true;
  return false;
}

function targetOf(notice: TaskNotification): NotificationTarget | null {
  const optional = [
    notice.meeting_id,
    notice.execution_id,
    notice.document_id,
    notice.person_id,
    notice.card_id,
  ];
  if (
    typeof notice.session_id !== "string" ||
    !IDENTIFIER.test(notice.session_id) ||
    optional.some((id) => id != null && (typeof id !== "string" || !IDENTIFIER.test(id)))
  )
    return null;
  return {
    session_id: notice.session_id,
    meeting_id: notice.meeting_id ?? null,
    execution_id: notice.execution_id ?? null,
    document_id: notice.document_id ?? null,
    person_id: notice.person_id ?? null,
    card_id: notice.card_id ?? null,
  };
}

/** window.atlas.alerts (preload/edges/alerts.ts). Only the main window's list of what needs the
 * user counts (`mainWindowPage`): no other page speaks for it. */
export function answerAlerts(
  alerts: ReturnType<typeof taskAlerts>,
  needs: { set(summary: NeedsSummary): void },
  mainWindowPage: () => unknown,
): void {
  answer(alertsEdge, {
    deviceId: alerts.deviceId,
    show: (_event, notice: TaskNotification) => alerts.show(notice),
    dismiss: (_event, filter: NotificationDismissFilter) => {
      alerts.dismiss(filter);
    },
    publishNeeds: (event, summary: NeedsSummary) => {
      if (event.sender === mainWindowPage()) needs.set(summary);
    },
  });
}
