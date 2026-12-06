// The rep's settings, as the Settings page shows them (old Atlas apps/desktop/src/renderer/views/
// atlas/SettingsTabs.tsx, SettingsAccount.tsx, lib/api's devices): the one alert with a switch,
// and the computers and phones signed in to the rep's Atlas, this one marked. A view model shaped
// like what the page shows; what each setting saves into is the engine's. An Atlas that keeps no
// settings (null) offers no control that would only fail: no switch, rename, export, forget or
// sign out; one that keeps some offers only those it backs.
import { queryOptions, useQuery } from "@tanstack/react-query";
import type { BriefSettings } from "../../contract/generated";
import { kept } from "./page-copy";
import { type AtlasSources, useSources } from "./sources";

export interface SettingsRead {
  /** What needs the rep, each morning: the built-in Morning brief routine's own switch; null where
   * this Atlas has no morning brief. */
  morningBrief: boolean | null;
  morningTime?: string;
  timezone?: string | null;
  /** How long before a meeting its brief comes, which meetings get one, and which a write-up. */
  preLead?: BriefSettings["pre_lead"];
  preMeetings?: BriefSettings["pre_meetings"];
  postMeetings?: BriefSettings["post_meetings"];
  /** Export and Forget everything are backed. */
  exports: boolean;
}

/** A browser, computer or phone signed in to the rep's Atlas. */
export interface Device {
  /** The computer's id on the device line where it has one, else its sign-in's. */
  id: string;
  /** Its own name: "MacBook Pro", or a browser's: "Chrome on a Mac". */
  name: string;
  /** What it is, as it said: "MacBook Pro · Apple M4". */
  model?: string | null;
  kind?: "phone" | "tablet" | "laptop" | "desktop" | "browser" | null;
  /** When it last checked in (ISO). */
  lastSeen: string;
  /** The computer this window runs on. */
  here: boolean;
  /** Its sign-in to the rep's Account (the gateway's Device), which Sign out ends; null for a
   * computer still on the key it was set up with, or where no gateway lists sign-ins. */
  signedInAs?: string | null;
  /** Whether it is a computer on the device line, which signing it out also forgets. */
  onTheLine?: boolean;
}

/** What Forget everything deleted, and how many people it kept Left out by address alone. */
export interface Forgotten {
  sessions: number;
  memory: boolean;
  kept_left_out: number;
}

/** Forget everything failed before Atlas was asked (this computer couldn't hold its Glances), so
 * nothing was deleted. */
export class ForgetNotAsked extends Error {}

/** A change to when the meeting briefs come and which meetings get them. */
export type BriefChanges = Partial<
  Pick<BriefSettings, "pre_lead" | "pre_meetings" | "post_meetings">
>;

export const SETTINGS_KEY = ["settings"] as const;
export const DEVICES_KEY = ["devices"] as const;
export const TIME_ZONE_KEY = ["time-zone"] as const;

/** The rep's time zone as Account shows it: its name and the computer it came from. */
export interface AccountTimeZone {
  /** Its IANA name: "Asia/Kolkata". */
  name: string;
  /** The computer it came from, in the rep's words: "this Mac", "ThinkPad"; null if gone. */
  from: string | null;
}

export function useSettings() {
  return useQuery(settingsQuery(useSources()));
}

export const settingsQuery = (sources: Pick<AtlasSources, "settings">) =>
  queryOptions({ queryKey: SETTINGS_KEY, queryFn: () => sources.settings(), ...kept });

export function useDevices() {
  return useQuery(devicesQuery(useSources()));
}

export const devicesQuery = (sources: Pick<AtlasSources, "devices">) =>
  queryOptions({ queryKey: DEVICES_KEY, queryFn: () => sources.devices(), ...kept });

export function useTimeZone() {
  return useQuery(timeZoneQuery(useSources()));
}

export const timeZoneQuery = (sources: Pick<AtlasSources, "timeZone">) =>
  queryOptions({ queryKey: TIME_ZONE_KEY, queryFn: () => sources.timeZone(), ...kept });

/** The rep's time zone's name, which the engine's mornings follow; none until it is read (or
 * where the engine has none), when this computer's clock stands in. */
export function useRepZone(): string | undefined {
  return useTimeZone().data?.name;
}
