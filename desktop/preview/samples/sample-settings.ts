// Sample settings for development (see sample.ts); a change lasts until the window reloads.
import { onTheirClock as on, SAMPLE_ZONE } from "./sample-dates";
import { sampleRoutines, sampleSetBriefTime, sampleSetRoutineOn } from "./sample-routines";
import type { Device, Forgotten, SettingsRead } from "../../src/renderer/api/settings";
import { sleep } from "../../src/renderer/lib/timers";

const DEVICES: Device[] = [
  {
    id: "mac",
    name: "MacBook Pro",
    model: "MacBook Pro · Apple M4",
    kind: "laptop",
    lastSeen: new Date().toISOString(),
    here: true,
  },
  {
    id: "phone",
    name: "iPhone 16",
    model: "iPhone 16 · Apple A18",
    kind: "phone",
    lastSeen: on(-1, 16, 10),
    here: false,
  },
];

const moment = (ms = 400) => sleep(ms);

let morningTime = "06:00";

export async function sampleSetMorningTime(time: string) {
  await moment(250);
  morningTime = time;
  await sampleSetBriefTime(time);
}

export async function sampleSettings(): Promise<SettingsRead> {
  const { routines } = await sampleRoutines();
  return {
    morningBrief: routines.find((r) => r.id === "brief:morning")?.on ?? true,
    morningTime,
    timezone: SAMPLE_ZONE,
    exports: true,
  };
}

export async function sampleSetMorningBrief(on: boolean) {
  await moment();
  await sampleSetRoutineOn("brief:morning", on);
}

export const sampleDevices = async () => DEVICES;

export const sampleTimeZone = async () => ({ name: SAMPLE_ZONE, from: "this Mac" });

/** Signing out of a sample changes nothing behind it: the Signed out page's Check again lets the
 * window back in. */
export const sampleSignOut = () => moment();

export async function sampleExportData() {
  await moment(800);
  return new TextEncoder().encode(JSON.stringify({ sessions: [], memory: "" }, null, 2));
}

export async function sampleForgetEverything(): Promise<Forgotten> {
  await moment(800);
  return { sessions: 24, memory: true, kept_left_out: 1 };
}
