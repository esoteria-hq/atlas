// Sample settings for development (see sample.ts): the morning brief, which is the sample built-in
// Morning brief routine's switch, the rep's MacBook in use and their phone seen yesterday, the
// Atlas balance's testing grant and no Atlas mailboxes yet. A change lasts
// until the window reloads.
import type { AtlasBalance } from "../../contract/generated";
import { on } from "./sample-dates";
import { sampleRoutines, sampleSetRoutineOn } from "./sample-routines";
import type { Device, Forgotten, SettingsRead } from "./settings";
import { sleep } from "../lib/timers";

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

export async function sampleSettings(): Promise<SettingsRead> {
  const { routines } = await sampleRoutines();
  return { morningBrief: routines.find((r) => r.id === "brief")?.on ?? true, exports: true };
}

export async function sampleSetMorningBrief(on: boolean) {
  await moment();
  await sampleSetRoutineOn("brief", on);
}

export const sampleDevices = async () => DEVICES;

export const sampleTimeZone = async () => ({ name: "America/New_York", from: "this Mac" });

export const sampleAtlasBalance = async (): Promise<AtlasBalance> => ({
  available_micro_usd: 1_000_000_000,
  held_micro_usd: 0,
  entries: [
    {
      id: "testing-grant",
      kind: "grant",
      amount_micro_usd: 1_000_000_000,
      at: Date.parse(on(-2, 9, 0)) / 1000,
      quote_id: null,
    },
  ],
});

export const sampleAtlasMailboxes = async () => [];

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
