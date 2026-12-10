// The user's settings and devices, as the Settings page shows them (ported from old Atlas
// apps/desktop/src/renderer/views/atlas/SettingsTabs.tsx).
import { queryOptions, useQuery } from "@tanstack/react-query";
import type { AtlasBalance, AtlasMailbox, BriefSettings } from "../../contract/generated";
import { ForgetNotAsked, useAccountApi } from "./engine-account";
import { kept } from "./page-copy";
import type { Rep } from "./rep"; // allow-word: rep

export { ForgetNotAsked };

export interface SettingsRead {
  /** What needs the user, each morning: the built-in Morning brief routine's own switch; null where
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

/** A browser, computer or phone signed in to the user's Atlas. */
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
  /** Its sign-in to the user's Account (the gateway's Device), which Sign out ends; null for a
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

/** A change to when the meeting briefs come and which meetings get them. */
export type BriefChanges = Partial<
  Pick<BriefSettings, "pre_lead" | "pre_meetings" | "post_meetings">
>;

export const SETTINGS_KEY = ["settings"] as const;
export const DEVICES_KEY = ["devices"] as const;
export const TIME_ZONE_KEY = ["time-zone"] as const;

/** The user's time zone as Account shows it: its name and the computer it came from. */
export interface AccountTimeZone {
  /** Its IANA name: "Asia/Kolkata". */
  name: string;
  /** The computer it came from, in the user's words: "this Mac", "ThinkPad"; null if gone. */
  from: string | null;
}

export interface AccountApi {
  rep(): Promise<Rep | null>; // allow-word: rep
  /** The user's settings; null where this Atlas keeps none. */
  settings(): Promise<SettingsRead | null>;
  setMorningBrief(on: boolean): Promise<void>;
  setMorningTime?(time: string): Promise<void>;
  /** Sets when the meeting briefs come and which meetings get them. */
  configureBriefs?(changes: BriefChanges): Promise<void>;
  /** The user's name, as every page says it. */
  renameRep(name: string): Promise<void>;
  /** The computers and phones signed in to the user's Atlas. */
  devices(): Promise<Device[]>;
  /** The user's time zone and the computer it came from; null until a computer says its zone. */
  timeZone(): Promise<AccountTimeZone | null>;
  /** The user's Atlas balance and its entries; null where this Atlas keeps none. */
  atlasBalance(): Promise<AtlasBalance | null>;
  /** The user's Atlas mailboxes, the soonest to end first; null where this Atlas keeps none. */
  atlasMailboxes(): Promise<AtlasMailbox[] | null>;
  /** Signs this computer out of Atlas; the user's other computers stay signed in. */
  signOut(): Promise<void>;
  /** Signs one of the Account's other Devices out, and forgets the computer it is; rejects when
   * nothing changed. */
  signOutDevice(device: Device): Promise<void>;
  /** Every session and the user's memory, as one JSON file. */
  exportData(): Promise<Uint8Array>;
  /** Deletes every session and the user's memory, now. */
  forgetEverything(): Promise<Forgotten>;
  /** Deletes stored Glances history and empties this computer's Glances outbox. */
  clearGlances(): Promise<number>;
}

export function useSettings() {
  return useQuery(settingsQuery(useAccountApi()));
}

export const settingsQuery = (sources: Pick<AccountApi, "settings">) =>
  queryOptions({ queryKey: SETTINGS_KEY, queryFn: () => sources.settings(), ...kept });

export function useDevices() {
  return useQuery(devicesQuery(useAccountApi()));
}

export const devicesQuery = (sources: Pick<AccountApi, "devices">) =>
  queryOptions({ queryKey: DEVICES_KEY, queryFn: () => sources.devices(), ...kept });

export function useTimeZone() {
  return useQuery(timeZoneQuery(useAccountApi()));
}

export const timeZoneQuery = (sources: Pick<AccountApi, "timeZone">) =>
  queryOptions({ queryKey: TIME_ZONE_KEY, queryFn: () => sources.timeZone(), ...kept });

/** The user's time zone's name, which the engine's mornings follow; none until it is read (or where
 * the engine has none), when this computer's clock stands in. */
export function useRepZone(): string | undefined {
  return useTimeZone().data?.name;
}
