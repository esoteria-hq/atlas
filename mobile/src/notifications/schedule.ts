import type { Meeting } from "../../../desktop/src/contract/generated";
export const day = 24 * 60 * 60 * 1000;
export const leads = [0, 5, 10, 15, 30] as const;
export type Lead = (typeof leads)[number];
export function getTimes(
  items: Pick<Meeting, "start" | "all_day" | "off_calendar" | "declined">[],
) {
  return [
    ...new Set(
      items
        .filter((m) => !m.all_day && !m.off_calendar && !m.declined)
        .map((m) => Date.parse(m.start))
        .filter(Number.isFinite),
    ),
  ].sort((a, b) => a - b);
}
export function plan(
  times: number[],
  minutes: Lead,
  fetched: number,
  now: number,
) {
  if (!minutes || fetched > now || now - fetched >= day) return [];
  return times
    .filter((time) => time <= fetched + day)
    .map((time) => time - minutes * 60000)
    .filter((time) => time > now)
    .slice(0, 32);
}

const prefix = "atlas.meeting.";
export function changes(pending: string[], times: number[]) {
  const desired = times.map((at) => ({ id: prefix + at, at }));
  return {
    cancel: pending.filter(
      (id) => id.startsWith(prefix) && !desired.some((d) => d.id === id),
    ),
    add: desired.filter((d) => !pending.includes(d.id)),
  };
}

/** The iOS queue belongs to the installation. Finish profile cleanup before the next profile writes. */
export function queue() {
  let tail = Promise.resolve();
  return (action: () => Promise<void>) => {
    const job = tail.then(action);
    tail = job.catch(() => {});
    return job;
  };
}
