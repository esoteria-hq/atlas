// The user's account as the engine serves it: name, devices, balance, sign-out, export and forget.
import { answerOf, type EngineClient, reason } from "../../shared/engine-client";
import type { AccountView, DevicePlatform, RepDevice, RpcMethods } from "../../contract/generated";
import { attempt } from "../lib/attempt";
import { $notForgotten, $signingOut, forgetOnSignOut } from "../store/sign-out";
import { defineEngineApi, useEngineApi } from "./engine-api";
import { emptyPageCopy } from "./page-copy";
import type { AccountApi, Device } from "./settings";

/** Forget everything failed before Atlas was asked (this computer couldn't hold its Glances), so
 * nothing was deleted. */
export class ForgetNotAsked extends Error {}

const COMPUTER_NAMES: Readonly<Record<DevicePlatform, string>> = {
  macos: "Mac",
  windows: "Windows PC",
  linux: "Linux computer",
};

type AccountResult = RpcMethods["rep.get"]["result"];

const ACCOUNT_CACHE_MS = 5_000;

interface AccountCache {
  inflight: Promise<AccountResult> | null;
  value: AccountResult | null;
  at: number;
  subscribed: boolean;
}

const accountCaches = new WeakMap<EngineClient, AccountCache>();

function cacheOf(engine: EngineClient): AccountCache {
  let cache = accountCaches.get(engine);
  if (!cache) {
    cache = { inflight: null, value: null, at: 0, subscribed: false };
    accountCaches.set(engine, cache);
  }
  return cache;
}

/** Clears the shared `rep.get` cache for `engine` so the next account read fetches fresh data. */
export function clearAccountCache(engine: EngineClient): void {
  const cache = accountCaches.get(engine);
  if (!cache) return;
  cache.value = null;
  cache.at = 0;
}

/** Coalesces concurrent and back-to-back `rep.get` reads across name, devices, zone and mail. */
export function readAccount(engine: EngineClient): Promise<AccountResult> {
  const cache = cacheOf(engine);
  if (!cache.subscribed) {
    cache.subscribed = true;
    const clear = () => clearAccountCache(engine);
    if (typeof engine.onState === "function")
      engine.onState((state) => {
        if (state !== "open") clear();
      });
    if (typeof engine.onProfileEvent === "function")
      engine.onProfileEvent("connections.changed", clear);
  }
  if (cache.value && Date.now() - cache.at < ACCOUNT_CACHE_MS) return Promise.resolve(cache.value);
  if (cache.inflight) return cache.inflight;
  const request = engine.request("rep.get", {}).then(
    (result) => {
      if (cache.inflight === request) {
        cache.inflight = null;
        cache.value = result;
        cache.at = Date.now();
      }
      return result;
    },
    (error: unknown) => {
      if (cache.inflight === request) cache.inflight = null;
      throw error;
    },
  );
  cache.inflight = request;
  return request;
}

/**
 * The user's name as the engine knows it, and renaming them: Home's greeting reads it in every
 * build.
 */
export function engineRep(engine: EngineClient): Pick<AccountApi, "rep" | "renameRep"> {
  return {
    rep: async () => {
      const { name, addresses } = await readAccount(engine);
      return { name, addresses };
    },
    renameRep: async (name) => {
      await engine.once("rep.rename", { name });
      clearAccountCache(engine);
    },
  };
}

/** The account group as the engine serves it; the user's name is read separately. */
export type AccountSources = Pick<
  AccountApi,
  | "devices"
  | "timeZone"
  | "atlasBalance"
  | "atlasMailboxes"
  | "signOut"
  | "signOutDevice"
  | "settings"
  | "setMorningBrief"
  | "setMorningTime"
  | "configureBriefs"
  | "exportData"
  | "forgetEverything"
  | "clearGlances"
>;

export function accountSources(engine: EngineClient): AccountSources {
  const read = () => readAccount(engine);
  const forget = (id: string) =>
    engine.once("rep.forget_device", { device_id: id }).then(
      () => {
        clearAccountCache(engine);
      },
      () => undefined,
    );
  return {
    devices: async () => {
      const [{ devices }, here, account] = await Promise.all([
        read(),
        window.atlas.thisDevice(),
        window.atlas.account.get().catch(() => null),
      ]);
      return listed(devices, here, account);
    },
    signOutDevice: async (device) => {
      if (!device.signedInAs) throw new Error("This device has no sign-in of its own to end.");
      await window.atlas.account.signOut(device.signedInAs);
      if (device.onTheLine) await forget(device.id);
    },
    timeZone: async () => {
      const [{ timezone, devices }, here] = await Promise.all([read(), window.atlas.thisDevice()]);
      if (!timezone) return null;
      const from = devices.find((device) => device.id === timezone.device_id);
      return {
        name: timezone.name,
        from: !from ? null : from.id === here ? `this ${COMPUTER_NAMES[from.platform]}` : from.name,
      };
    },
    atlasBalance: () => engine.request("balance.read", {}),
    atlasMailboxes: async () => (await engine.request("atlas_mailbox.list", {})).mailboxes,
    signOut: async () => {
      engine.endHold();
      clearAccountCache(engine);
      $signingOut.set(true);
      try {
        const here = await window.atlas.thisDevice();
        await window.atlas.signIn.signOut();
        await engine.once("rep.forget_device", { device_id: here }).catch(() => undefined);
        // The key has ended, so what couldn't be deleted doesn't make the sign-out fail: Signed
        // out says it, and opens Atlas again once a try deletes it.
        const left = await forgetOnSignOut();
        if (left.length) {
          $notForgotten.set(left);
          $signingOut.set(false);
          return;
        }
        await window.atlas.signIn.reopen();
      } catch (error) {
        $signingOut.set(false);
        throw error;
      }
    },
    settings: async () => {
      const settings = await engine.request("brief.settings", {});
      return {
        morningBrief: settings.morning,
        morningTime: settings.morning_time,
        timezone: settings.timezone,
        preLead: settings.pre_lead,
        preMeetings: settings.pre_meetings,
        postMeetings: settings.post_meetings,
        exports: true,
      };
    },
    configureBriefs: async (changes) => {
      await engine.once("brief.configure", changes);
    },
    setMorningTime: async (morning_time) => {
      await engine.once("brief.configure", { morning_time });
    },
    setMorningBrief: async (morning) => {
      await engine.once("brief.configure", { morning });
    },
    exportData: async () => {
      const exported = await engine.request("rep.export", {});
      return new TextEncoder().encode(JSON.stringify(exported, null, 2));
    },
    forgetEverything: async () => {
      const release = () =>
        window.atlas.mac
          .releaseGlances()
          .catch((error: unknown) =>
            console.warn(`Forget everything couldn't let this Mac's Glances go: ${reason(error)}`),
          );
      const held = await attempt(window.atlas.mac.holdGlances());
      if (!held.ok) {
        await release();
        throw new ForgetNotAsked(reason(held.error));
      }
      try {
        const forgot = await engine.once("rep.forget", {}).then(answerOf);
        await emptyPageCopy();
        return forgot;
      } finally {
        await release();
      }
    },
    clearGlances: async () => {
      const release = () =>
        window.atlas.mac
          .releaseGlances()
          .catch((error: unknown) =>
            console.warn(`Clear Glances couldn't let this Mac's Glances go: ${reason(error)}`),
          );
      const held = await attempt(window.atlas.mac.holdGlances());
      if (!held.ok) {
        await release();
        throw new Error(reason(held.error));
      }
      try {
        const cleared = await engine.once("desktop.glances_clear", {}).then(answerOf);
        return cleared.cleared;
      } finally {
        await release();
      }
    },
  };
}

export const accountApi = defineEngineApi<AccountApi>("account", (engine) => ({
  ...engineRep(engine),
  ...accountSources(engine),
}));

export function useAccountApi(): AccountApi {
  return useEngineApi(accountApi);
}

function listed(computers: RepDevice[], here: string, account: AccountView | null): Device[] {
  const computer = (device: RepDevice): Device => ({
    id: device.id,
    name: device.name,
    model: COMPUTER_NAMES[device.platform],
    kind: null,
    lastSeen: new Date(device.last_seen * 1000).toISOString(),
    here: device.id === here,
    signedInAs: null,
    onTheLine: true,
  });
  if (!account) return computers.map(computer);
  const signedIn = new Set(account.devices.map((d) => d.id));
  const signIns = account.devices.map((signIn): Device => {
    const on = computers.find((d) => d.signed_in_as === signIn.id);
    const seen = Math.max(signIn.last_seen, on?.last_seen ?? 0);
    return {
      id: on?.id ?? signIn.id,
      name: on?.name ?? signIn.label,
      model: signIn.kind === "website" ? "Browser" : on ? COMPUTER_NAMES[on.platform] : null,
      kind: signIn.kind === "website" ? "browser" : null,
      lastSeen: new Date(seen * 1000).toISOString(),
      here: signIn.here || on?.id === here,
      signedInAs: signIn.id,
      onTheLine: on !== undefined,
    };
  });
  const rest = computers.filter((d) => !d.signed_in_as || !signedIn.has(d.signed_in_as));
  return [...signIns, ...rest.map(computer)];
}
