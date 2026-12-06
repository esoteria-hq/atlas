// What this computer does when the engine asks over the device line: each method belongs to an app
// the rep switches on here, and an ask for an app switched off is refused before anything is read.
import type {
  DeviceAsk,
  DeviceMethods,
  DeviceConnector,
  DeviceRefusalCode,
  DeviceResult,
} from "../../contract/generated";

/** An ask this computer won't or can't do; `message` says why in the rep's words. */
export class DeviceRefused extends Error {
  constructor(
    readonly code: DeviceRefusalCode,
    message: string,
  ) {
    super(message);
  }
}

export type DeviceMethod = keyof DeviceMethods;

/** How this computer does each method, given its params. */
export type DeviceHandlers = {
  [M in DeviceMethod]: (params: DeviceMethods[M]["params"]) => Promise<DeviceMethods[M]["result"]>;
};

/** Each app as the rep knows it. */
export const CONNECTOR_NAMES: Record<DeviceConnector, string> = {
  apple_notes: "Apple Notes",
  imessage: "iMessage",
  mac_files: "Files",
  mac_commands: "Commands",
  mac_apps: "Apps",
  mac_contacts: "Contacts",
  apple_mail: "Mail",
  obsidian: "Obsidian",
  mac_glances: "Glances",
};

/** The app each method reaches. */
export const CONNECTOR_OF: Record<DeviceMethod, DeviceConnector> = {
  "obsidian.search": "obsidian",
  "obsidian.read": "obsidian",
  "obsidian.write": "obsidian",
  "notes.search": "apple_notes",
  "notes.read": "apple_notes",
  "notes.create": "apple_notes",
  "notes.append": "apple_notes",
  "imessage.search": "imessage",
  "imessage.read": "imessage",
  "imessage.send": "imessage",
  "imessage.stage": "imessage",
  "imessage.attachment": "imessage",
  "imessage.chats": "imessage",
  "imessage.activity": "imessage",
  "contacts.find": "mac_contacts",
  "mail.accounts": "apple_mail",
  "mail.search": "apple_mail",
  "mail.read": "apple_mail",
  "mail.draft": "apple_mail",
  "files.scope": "mac_files",
  "files.changed": "mac_files",
  "files.present": "mac_files",
  "files.fetch": "mac_files",
  "files.search": "mac_files",
  "files.list": "mac_files",
  "files.read": "mac_files",
  "files.open": "mac_files",
  "files.change": "mac_files",
  "files.write": "mac_files",
  // The user's Claude Code or Codex setup is files on this Mac, read after its card
  // (docs/adr/2026-11-12-atlas-reads-the-users-coding-tool-setup-after-its-card.md).
  "coding_tools.read": "mac_files",
  "commands.run": "mac_commands",
  "commands.shell": "mac_commands",
  "commands.check": "mac_commands",
  "commands.stop": "mac_commands",
  // A coding job on this Mac is approved under Commands' Execution setting
  // (docs/adr/2026-11-07-a-coding-job-on-the-mac-is-approved-once.md).
  "coding.start": "mac_commands",
  "coding.reply": "mac_commands",
  "coding.stop": "mac_commands",
  "coding.status": "mac_commands",
  "coding.dump": "mac_commands",
  "coding.transcript": "mac_commands",
  // Removing a job's folder tells a Project folder's git its side copy is gone, a change.
  "coding.remove": "mac_commands",
  // A read of the user's Project folders, which a coding job on this Mac starts from.
  "coding.projects": "mac_commands",
  // A read of a coding job's pull request with the user's own gh, for news GitHub sends no webhook
  // of (a Repository the user didn't pick).
  "coding.pull_request": "mac_commands",
  "coding.artifact": "mac_commands",
  "apps.list": "mac_apps",
  "apps.resolve": "mac_apps",
  "apps.permissions": "mac_apps",
  "apps.state": "mac_apps",
  "apps.screenshot": "mac_apps",
  "apps.click": "mac_apps",
  "apps.drag": "mac_apps",
  "apps.move": "mac_apps",
  "apps.scroll": "mac_apps",
  "apps.key": "mac_apps",
  "apps.type": "mac_apps",
  "apps.set_value": "mac_apps",
  "apps.action": "mac_apps",
  "apps.wait": "mac_apps",
};

/** The asks answered whatever their app's switch says: stopping a coding job changes nothing on
 * this computer but ending what the user already let start, so the card's Stop still reaches a
 * job after Commands is switched off. */
const ANY_TIME = new Set<DeviceMethod>(["coding.stop"]);

/** Answers asks with `handlers`, refusing any for an app not in `switchedOn()` at that moment
 * (`ANY_TIME` aside). */
export function answerer(
  switchedOn: () => readonly DeviceConnector[],
  handlers: Partial<DeviceHandlers>,
): (ask: DeviceAsk) => Promise<DeviceResult> {
  return async (ask) => {
    const connector = CONNECTOR_OF[ask.method];
    const handled = connector ? handlerFor(handlers, ask.method) : undefined;
    if (!connector || !handled) {
      throw new DeviceRefused("bad_request", `This computer can't do ${ask.method}.`);
    }
    if (!switchedOn().includes(connector) && !ANY_TIME.has(ask.method)) {
      throw new DeviceRefused(
        "switched_off",
        `${CONNECTOR_NAMES[connector]} is switched off on this computer.`,
      );
    }
    return handled(ask.params);
  };
}

/** The handler for `method`, taking that method's params; undefined where this computer has none. */
function handlerFor<M extends DeviceMethod>(
  handlers: Partial<DeviceHandlers>,
  method: M,
): ((params: DeviceMethods[M]["params"]) => Promise<DeviceResult>) | undefined {
  return handlers[method];
}
