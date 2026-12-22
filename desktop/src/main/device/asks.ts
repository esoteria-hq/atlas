// What this computer does when the engine asks over the device line: an ask for an app switched
// off here is refused before anything is read.
import type {
  DeviceAsk,
  DeviceMethods,
  DeviceConnector,
  DeviceRefusalCode,
  DeviceResult,
} from "../../contract/generated";

/** An ask this computer won't or can't do; `message` says why in the user's words. */
export class DeviceRefused extends Error {
  constructor(
    readonly code: DeviceRefusalCode,
    message: string,
  ) {
    super(message);
  }
}

export type DeviceMethod = keyof DeviceMethods;

export type DeviceHandlers = {
  [M in DeviceMethod]: (
    params: DeviceMethods[M]["params"],
    signal?: AbortSignal,
  ) => Promise<DeviceMethods[M]["result"]>;
};

export const CONNECTOR_NAMES: Record<DeviceConnector, string> = {
  apple_notes: "Apple Notes",
  imessage: "iMessage",
  mac_files: "Files",
  mac_commands: "Commands",
  mac_apps: "Apps",
  mac_screen_control: "Full-screen control",
  mac_contacts: "Contacts",
  apple_mail: "Mail",
  obsidian: "Obsidian",
  mac_glances: "Glances",
};

export const CONNECTOR_OF: Partial<Record<DeviceMethod, DeviceConnector>> = {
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
  "files.patch": "mac_files",
  // Read after its card
  // (docs/adr/2026-11-12-atlas-reads-the-users-coding-tool-setup-after-its-card.md).
  "coding_tools.read": "mac_files",
  "commands.run": "mac_commands",
  "commands.shell": "mac_commands",
  "commands.check": "mac_commands",
  "commands.stop": "mac_commands",
  // Approved under Commands' Execution setting
  // (docs/adr/2026-11-07-a-coding-job-on-the-mac-is-approved-once.md).
  "coding.start": "mac_commands",
  "coding.reply": "mac_commands",
  "coding.stop": "mac_commands",
  "coding.status": "mac_commands",
  "coding.dump": "mac_commands",
  "coding.transcript": "mac_commands",
  "coding.remove": "mac_commands",
  "coding.projects": "mac_commands",
  // A read of a coding job's pull request with the user's own gh, for news GitHub sends no webhook
  // of (a Repository the user didn't pick).
  "coding.pull_request": "mac_commands",
  "coding.artifact": "mac_commands",
  "coding.check": "mac_commands",
  "coding.diff": "mac_commands",
  "coding.open_folder": "mac_commands",
  "code.read": "mac_commands",
  "code.edit": "mac_commands",
  "code.write": "mac_commands",
  "code.grep": "mac_commands",
  "code.glob": "mac_commands",
  "code.shell": "mac_commands",
  "code.shell_check": "mac_commands",
  "code.shell_stop": "mac_commands",
  "code.git_context": "mac_commands",
  "code.git_status": "mac_commands",
  "code.git_diff": "mac_commands",
  "code.git_worktrees": "mac_commands",
  "code.git_action": "mac_commands",
  "code.script": "mac_commands",
  "code.skills": "mac_commands",
  "code.checkpoint_snapshot": "mac_commands",
  "code.checkpoint_restore": "mac_commands",
  "code.diff_snapshot": "mac_commands",
  "code.archive_segment": "mac_commands",
  "code.worktree_create": "mac_commands",
  "code.worktree_finalize": "mac_commands",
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
  "apps.focus": "mac_apps",
  "apps.wait": "mac_apps",
  "screen.lease_start": "mac_screen_control",
  "screen.lease_suspend": "mac_screen_control",
  "screen.lease_resume": "mac_screen_control",
  "screen.lease_end": "mac_screen_control",
  "screen.screenshot": "mac_screen_control",
  "screen.click": "mac_screen_control",
  "screen.drag": "mac_screen_control",
  "screen.move": "mac_screen_control",
  "screen.scroll": "mac_screen_control",
  "screen.key": "mac_screen_control",
  "screen.type": "mac_screen_control",
  "screen.hit_test": "mac_screen_control",
};

const BUILTIN_METHODS: ReadonlySet<string> = new Set<DeviceMethod>([
  "canvas.render",
  "picture.render",
]);

export const isDeviceMethod = (method: unknown): method is DeviceMethod =>
  typeof method === "string" &&
  (Object.hasOwn(CONNECTOR_OF, method) || BUILTIN_METHODS.has(method));

const ALLOWED_WHEN_SWITCHED_OFF = new Set<DeviceMethod>([
  "coding.stop",
  "commands.stop",
  "code.shell_stop",
  "screen.lease_suspend",
  "screen.lease_end",
]);

/** Answers asks with `handlers`, refusing any for an app not in `switchedOn()` at that moment
 * (`BUILTIN_METHODS` and `ALLOWED_WHEN_SWITCHED_OFF` aside). */
export function answerer(
  switchedOn: () => readonly DeviceConnector[],
  handlers: Partial<DeviceHandlers>,
  platform: NodeJS.Platform = process.platform,
): (ask: DeviceAsk, signal?: AbortSignal) => Promise<DeviceResult> {
  return async (ask, signal) => {
    const handled = handlerFor(handlers, ask.method);
    if (BUILTIN_METHODS.has(ask.method)) {
      if (!handled) {
        throw new DeviceRefused("bad_request", `This computer can't do ${ask.method}.`);
      }
      return handled(ask.params, signal);
    }
    const connector = CONNECTOR_OF[ask.method];
    if (!connector || !handled) {
      throw new DeviceRefused("bad_request", `This computer can't do ${ask.method}.`);
    }
    const allowedOff =
      ALLOWED_WHEN_SWITCHED_OFF.has(ask.method) ||
      (ask.method === "files.open" && platform !== "darwin");
    if (!switchedOn().includes(connector) && !allowedOff) {
      throw new DeviceRefused(
        "switched_off",
        `${CONNECTOR_NAMES[connector]} is switched off on this computer.`,
      );
    }
    return handled(ask.params, signal);
  };
}

function handlerFor<M extends DeviceMethod>(
  handlers: Partial<DeviceHandlers>,
  method: M,
):
  | ((params: DeviceMethods[M]["params"], signal?: AbortSignal) => Promise<DeviceResult>)
  | undefined {
  return handlers[method];
}
