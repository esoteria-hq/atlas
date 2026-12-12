import type {
  RoutineReadResult,
  RoutineSaveParams,
  RoutineTrigger,
  RoutineView,
  ScheduleTrigger,
} from "../../../desktop/src/contract/generated";

export type Draft = {
  name: string;
  task: string;
  description: string;
  trigger: RoutineTrigger;
  ends?: number | null;
  when?: string | null;
};
export type Repeat = "daily" | "weekdays" | "weekly";
export const dateOf = (seconds: number, zone?: string) =>
  new Date(seconds * 1000).toLocaleString(undefined, {
    weekday: "short",
    day: "numeric",
    month: "short",
    hour: "numeric",
    minute: "2-digit",
    timeZone: zone,
  });
export function timed(
  time: string,
  days: Repeat,
  zone: string,
  weekday = 1,
): ScheduleTrigger | null {
  if (!/^([01]\d|2[0-3]):[0-5]\d$/.test(time)) return null;
  const [h, m] = time.split(":").map(Number);
  return {
    kind: "schedule",
    cron: `${m} ${h} * * ${days === "daily" ? "*" : days === "weekdays" ? "1-5" : weekday}`,
    timezone: zone,
  };
}
export function description(trigger: RoutineTrigger | null) {
  if (!trigger) return "When needed";
  if (trigger.kind === "once")
    return (
      "Once · " +
      dateOf(trigger.at, trigger.timezone ?? undefined) +
      (trigger.timezone ? " · " + trigger.timezone : "")
    );
  if (trigger.kind === "event")
    return trigger.source === "custom.webhook"
      ? "When a verified webhook arrives"
      : "On " +
          trigger.source.replaceAll(".", " ") +
          (trigger.about ? " · " + trigger.about : "");
  if (trigger.kind === "github")
    return "GitHub · " + trigger.repo + (trigger.pr ? " #" + trigger.pr : "");
  const [m, h, d, month, w] = trigger.cron.split(" ");
  const cadence =
    w === "*"
      ? "Daily"
      : w === "1-5"
        ? "Weekdays"
        : /^[0-6]$/.test(w)
          ? "Every " +
            [
              "Sunday",
              "Monday",
              "Tuesday",
              "Wednesday",
              "Thursday",
              "Friday",
              "Saturday",
            ][Number(w)]
          : null;
  const when =
    cadence && d === "*" && month === "*" && /^\d+$/.test(m) && /^\d+$/.test(h)
      ? cadence + " · " + h.padStart(2, "0") + ":" + m.padStart(2, "0")
      : "Custom schedule · " + trigger.cron;
  return when + (trigger.timezone ? " · " + trigger.timezone : "");
}

export function change(
  draft: Draft,
  saved?: Pick<
    RoutineView,
    "id" | "revision" | "enabled" | "max_delay_seconds"
  >,
  keep = false,
): RoutineSaveParams {
  return {
    name: draft.name.trim(),
    instruction: draft.task.trim(),
    description: draft.description.trim() || null,
    trigger: draft.trigger,
    ends_at: draft.ends ?? null,
    ...(saved
      ? {
          id: saved.id,
          expected_revision: saved.revision,
          enabled: saved.enabled,
          max_delay_seconds: saved.max_delay_seconds,
          preserve_memory: keep,
        }
      : {}),
  };
}

export function fromReading(read: RoutineReadResult): Draft {
  if (read.problem || !read.trigger)
    throw new Error(read.problem || "Add a time or an event for this routine.");
  return {
    name: read.name,
    description: read.description,
    task: read.task,
    trigger: read.trigger,
    when: read.schedule_said,
    ends: read.ends_at,
  };
}

const built: Record<string, string> = {
  "brief:morning": "What needs you each morning.",
  "brief:pre": "Prepare a brief before each meeting.",
  "brief:post": "Write up recorded meetings when they end.",
};
export const does = (r: RoutineView) => built[r.id] || r.description || "";
export const state = (r: RoutineView) =>
  r.deleted
    ? "Deleted"
    : r.ended
      ? "Ended"
      : r.stuck
        ? "Needs attention"
        : r.runs?.some((t) => t.status === "running")
          ? "Running"
          : !r.enabled
            ? "Paused"
            : r.next_at
              ? "Next · " + dateOf(r.next_at)
              : r.cadence || description(r.trigger);
