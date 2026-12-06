// The rep as the window knows them, served by the engine in a packaged build and in tests
// (`rep.get`; `bun run dev` keeps its samples): their name for Home's greeting, the rail's
// account row, Account and Calendar; their mailbox; the browsers and computers signed in to their Atlas, this
// one marked: the Account's sign-ins as the gateway lists them (window.atlas.account), each under
// the computer on the device line it is, with the computers on the key they were set up with, and
// signing another one out (the gateway ends the sign-in, the engine forgets the computer); their
// time zone and the computer it came from; their Atlas balance and its entries (`balance.read`);
// their Atlas mailboxes (`atlas_mailbox.list`); a rename; and signing this computer out (main
// stops its device line and forgets its token, then the engine forgets it, the page copy and
// unsent drafts go, and Atlas opens again).
// Privacy's two doors: every session the user had
// with Atlas, its memory of them and the Glances kept as one file (`rep.export`), or forgotten for
// good (the Glances waiting on this Mac held and deleted, then `rep.forget`, the page copy emptied,
// then let go). // allow-word: rep
import { answerOf, reason } from "../../shared/engine-client";
import type { AccountView, DevicePlatform, RepDevice } from "../../contract/generated";
import type { EngineClient } from "../../shared/engine-client";
import { attempt } from "../lib/attempt";
import { forgetUnsent } from "../store/unsent";
import { emptyPageCopy, forgetPageCopy } from "./page-copy";
import { type Device, ForgetNotAsked } from "./settings";
import type { Reads } from "./source-map";

/** What a computer is called, by the platform it said. */
const COMPUTER_NAMES: Readonly<Record<DevicePlatform, string>> = {
  macos: "Mac",
  windows: "Windows PC",
  linux: "Linux computer",
};

/** The rep's name as the engine knows it, and renaming them: Home's greeting reads it in every
 * build. */
export function engineRep(engine: EngineClient): Reads<"rep"> {
  return {
    rep: async () => {
      const { name, addresses } = await engine.request("rep.get", {});
      return { name, addresses };
    },
    renameRep: async (name) => {
      await engine.once("rep.rename", { name });
    },
  };
}

/** The account group as the engine serves it; the user's name is read separately. */
export function accountSources(engine: EngineClient): Reads<"account"> {
  const read = () => engine.request("rep.get", {});
  // A computer signed out of its sign-in stays listed by the engine until forgotten; one it
  // couldn't forget only stays listed.
  const forget = (id: string) =>
    engine.once("rep.forget_device", { device_id: id }).then(
      () => undefined,
      () => undefined,
    );
  const mailAccount = async () => {
    const { mailbox } = await read();
    return mailbox ? { provider: mailbox.provider, account: mailbox.address } : null;
  };
  return {
    devices: async () => {
      const [{ devices }, here, account] = await Promise.all([
        read(),
        window.atlas.thisDevice(),
        window.atlas.account.get(),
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
    mailAccount,
    signOut: async () => {
      // A press still waiting for the window's first socket never goes once the user pressed Sign
      // out, even when the socket opens while main signs out.
      engine.endHold();
      const here = await window.atlas.thisDevice();
      // Main stops this computer's line first, so nothing brings it back once the engine forgets
      // it. Signed out either way: one the engine couldn't forget only stays listed.
      await window.atlas.signIn.signOut();
      await engine.once("rep.forget_device", { device_id: here }).catch(() => undefined);
      await forgetPageCopy();
      await forgetUnsent();
      await window.atlas.signIn.reopen();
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
      // The Glances waiting on this Mac are held first, and none is sent until the engine is
      // done, so nothing from before the forget reaches it after. If holding them fails, Atlas
      // is never asked. If letting them go fails, the forget still stands: that is only logged.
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
  };
}

/** The devices Account lists: each of the Account's sign-ins under the computer it is (or as the
 * browser it is), then the computers no sign-in of the Account names (on the key they were set up
 * with); without a gateway's list, the computers alone. */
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
