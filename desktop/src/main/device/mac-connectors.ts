// The apps Atlas reaches on this Mac, as the Connectors page shows them: each switched on or off by
// the rep (each switch told to the engine at once), and whether macOS still has to allow Atlas in:
// Automation for Notes, asked through its prompt; Full Disk Access for Messages, and for Commands
// to read other apps' data, which macOS only lets the user turn on in System Settings and which
// takes hold once Atlas reopens; macOS's own prompt for each of Files' folders, shown only when
// the user switches Files or a folder on (or allows them in onboarding), never at a moment nobody
// pressed for; Accessibility and Screen Recording for Apps, which drives
// any app through the Helper; Contacts for the Mac's own Contacts, asked through its prompt when
// the user switches it on; Automation for Mail, as for Notes. Only a Mac has them.
import {
  MAC_FOLDERS,
  type MacConnector,
  type MacConnectorState,
  type MacFolder,
  type MacFolderState,
} from "../../preload/bridge";
import { FULL_DISK_ACCESS } from "../imessage/messages";
import { CONTACTS_SETTINGS } from "../mac-contacts/contacts";
import { AUTOMATION_SETTINGS } from "../osascript";

const FILES_AND_FOLDERS =
  "x-apple.systempreferences:com.apple.preference.security?Privacy_FilesAndFolders";

type Access = "allowed" | "needs_permission";

const ACCESSIBILITY =
  "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility";

export interface MacConnectorPorts {
  platform: string;
  /** What is switched on here, as remembered. */
  connectors: { read(): MacConnector[]; write(connectors: MacConnector[]): void };
  /** The folders Files leaves out here, as remembered. */
  foldersOff: { read(): MacFolder[]; write(folders: MacFolder[]): void };
  /** Tell the engine what is switched on here now. */
  switched(): void;
  /** Whether macOS lets Atlas control Notes; shows its prompt the first time. */
  notesAccess(): Promise<Access>;
  /** Whether macOS gives Atlas Full Disk Access (found out by opening Messages' database);
   * never prompts. */
  fullDiskAccess(): Access;
  /** Whether macOS lets Atlas drive apps (Accessibility) and see their windows (Screen
   * Recording), asked of the Helper; never prompts. */
  appsAccess(): Promise<Access>;
  /** Whether macOS lets Atlas read Contacts, asked of the Helper; `asking` shows macOS's prompt
   * the first time. */
  contactsAccess(asking: boolean): Promise<Access>;
  /** Whether macOS lets Atlas control Mail; shows its prompt the first time. */
  mailAccess(): Promise<Access>;
  /** Asks macOS to let Atlas control Messages (its prompt, the first time), so the prompt comes
   * as the user switches iMessage on, never on an approved send. */
  messagesAutomation(): Promise<void>;
  /** Whether macOS lets Atlas into the folder; one the user was never asked for waits, unopened. */
  folderAccess(folder: MacFolder): Promise<Access>;
  /** The user pressed to let Atlas into `folders`: opening each next shows macOS's prompt. */
  folderAsked(folders: readonly MacFolder[]): void;
  openExternal(url: string): Promise<void>;
  /** Quit and open Atlas again, so a permission granted while it ran takes hold. */
  reopen(): void;
}

/** One app on this Mac: how Atlas finds out whether macOS lets it in, and where the rep allows it. */
interface MacApp {
  /** Whether macOS lets Atlas in now; may show macOS's prompt, and for one that only shows it
   * when asked, does so only when `asking` (the user switching it on). */
  access(asking: boolean): Promise<Access>;
  /** The System Settings page where the rep lets Atlas in. */
  settings: string;
  /** Finding out asks nothing of the rep, so it is found out again each time the page reads. */
  checkedEachRead: boolean;
  /** macOS has no prompt for it: switched on while refused, its System Settings page opens. */
  noPrompt: boolean;
}

/** The apps this Mac has, in the order the page lists them. */
const ON_A_MAC: MacConnector[] = [
  "apple_notes",
  "imessage",
  "mac_files",
  "mac_commands",
  "mac_apps",
  "mac_contacts",
  "apple_mail",
];

/** On Windows, Commands and Apps: commands that change the computer run in PowerShell
 * (`mac-commands/shell.ts`), and the Helper drives apps through UI Automation, which Windows asks
 * no permission for. */
const ON_WINDOWS: MacConnector[] = ["mac_commands", "mac_apps"];

/** On Linux, Commands: commands that change the computer run in the user's own shell
 * (`mac-commands/shell.ts`), and coding jobs with them, which Linux asks no permission for. */
const ON_LINUX: MacConnector[] = ["mac_commands"];

const HERE: Partial<Record<string, MacConnector[]>> = {
  darwin: ON_A_MAC,
  win32: ON_WINDOWS,
  linux: ON_LINUX,
};

export function createMacConnectors(ports: MacConnectorPorts) {
  const here = HERE[ports.platform] ?? [];
  const needsPermission = new Set<MacConnector>();
  const folders = filesFolders(ports);
  const apps = macApps(ports, folders);
  const isOn = (connector: MacConnector) => ports.connectors.read().includes(connector);

  const states = (): MacConnectorState[] =>
    here.map((connector) => {
      const on = isOn(connector);
      const state = { connector, on, needsPermission: on && needsPermission.has(connector) };
      return connector === "mac_files" ? { ...state, folders: folders.states(on) } : state;
    });

  /** Finds out whether macOS lets Atlas in. Files' folders found out about are told to the engine,
   * which reads only those Atlas may open: a prompt answered after the switch was told, or a
   * folder allowed in System Settings since (the line sends only what changed). */
  const check = async (connector: MacConnector, asking = false) => {
    if ((await apps[connector].access(asking)) === "needs_permission")
      needsPermission.add(connector);
    else needsPermission.delete(connector);
    if (connector === "mac_files") ports.switched();
  };

  /** Each app read finds out about again: one still waiting on macOS, and those switched on whose
   * finding out asks nothing of the user. */
  const checkedAgain = () =>
    new Set<MacConnector>([
      ...needsPermission,
      ...here.filter((connector) => isOn(connector) && apps[connector].checkedEachRead),
    ]);

  const keep = (write: () => void) => {
    try {
      write();
    } catch {
      // Switched for this launch; the file is written again on the next change.
    }
  };
  const remember = (write: () => void) => {
    keep(write);
    ports.switched();
  };

  return {
    /** Each app here; one still waiting on macOS is checked again, so allowing it shows, and
     * those finding out asks nothing of the rep, switched on, every time. */
    async read(): Promise<MacConnectorState[]> {
      for (const connector of checkedAgain()) await check(connector);
      return states();
    },
    /** As `read`, but never a check that may bring up macOS's prompt (Files' folders, found out
     * by opening each): Settings' This Mac reads this way, so opening it asks nothing. */
    async readQuietly(): Promise<MacConnectorState[]> {
      for (const connector of checkedAgain()) {
        if (connector !== "mac_files") await check(connector);
      }
      return states();
    },
    async switchOn(connector: MacConnector): Promise<MacConnectorState[]> {
      if (!here.includes(connector)) return states();
      const on = ports.connectors.read();
      if (!on.includes(connector)) remember(() => ports.connectors.write([...on, connector]));
      await check(connector, true);
      if (apps[connector].noPrompt && needsPermission.has(connector)) {
        await ports.openExternal(apps[connector].settings);
      }
      return states();
    },
    async switchOff(connector: MacConnector): Promise<MacConnectorState[]> {
      remember(() =>
        ports.connectors.write(ports.connectors.read().filter((r) => r !== connector)),
      );
      needsPermission.delete(connector);
      return states();
    },
    /** Leaves one of Files' folders in or out; one left in while Files is on asks macOS into it,
     * and the engine is told once macOS answered. */
    async switchFolder(folder: MacFolder, on: boolean): Promise<MacConnectorState[]> {
      keep(() => folders.switch(folder, on));
      if (await folders.recheck(folder, on && isOn("mac_files"))) needsPermission.add("mac_files");
      else needsPermission.delete("mac_files");
      ports.switched();
      return states();
    },
    /** The System Settings page where macOS lets Atlas into it. Files asks first: a folder never
     * asked for isn't listed there yet, and macOS's own prompt is the shorter way in. */
    async openSettings(connector: MacConnector): Promise<void> {
      if (!here.includes(connector)) return;
      if (connector === "mac_files") {
        await check(connector, true);
        if (!needsPermission.has(connector)) return;
      }
      await ports.openExternal(apps[connector].settings);
    },
    reopen: () => ports.reopen(),
    /** An ask found macOS refusing Atlas: the page says so until it allows it. */
    refusedBy(connector: MacConnector): void {
      needsPermission.add(connector);
    },
  };
}

/** Each app on a Mac, one entry each. */
function macApps(
  ports: MacConnectorPorts,
  folders: ReturnType<typeof filesFolders>,
): Record<MacConnector, MacApp> {
  return {
    apple_notes: {
      access: () => ports.notesAccess(),
      settings: AUTOMATION_SETTINGS,
      checkedEachRead: false,
      noPrompt: false,
    },
    imessage: {
      access: async (asking) => {
        if (asking) await ports.messagesAutomation();
        return ports.fullDiskAccess();
      },
      settings: FULL_DISK_ACCESS,
      checkedEachRead: true,
      noPrompt: true,
    },
    // Switched on, macOS asks into each folder left in; one refused before gets no prompt, so
    // while any stays refused its Files and Folders page opens.
    mac_files: {
      access: (asking) => folders.access(asking),
      settings: FILES_AND_FOLDERS,
      checkedEachRead: true,
      noPrompt: true,
    },
    // A command reads the user's own folders without it; other apps' data needs Full Disk Access.
    // Windows and Linux keep no such permission.
    mac_commands: {
      access: async () => (ports.platform === "darwin" ? ports.fullDiskAccess() : "allowed"),
      settings: FULL_DISK_ACCESS,
      checkedEachRead: true,
      noPrompt: true,
    },
    // Driving an app needs Accessibility, and seeing its window Screen Recording; the page sends
    // the user to Accessibility first, which onboarding has usually turned on with the keys.
    // Windows asks neither, so a Helper still starting there is never read as a refusal.
    mac_apps: {
      access: async () => (ports.platform === "darwin" ? ports.appsAccess() : "allowed"),
      settings: ACCESSIBILITY,
      checkedEachRead: true,
      noPrompt: true,
    },
    // Read through the Helper's Contacts framework commands; its prompt only at switch-on.
    mac_contacts: {
      access: (asking) => ports.contactsAccess(asking),
      settings: CONTACTS_SETTINGS,
      checkedEachRead: true,
      noPrompt: false,
    },
    // As Notes: Automation for Mail, its prompt from the probe at switch-on.
    apple_mail: {
      access: () => ports.mailAccess(),
      settings: AUTOMATION_SETTINGS,
      checkedEachRead: false,
      noPrompt: false,
    },
  };
}

/** Files' folders on this Mac: which the rep leaves in, and which macOS keeps Atlas out of. */
function filesFolders(ports: MacConnectorPorts) {
  const refused = new Set<MacFolder>();
  const on = () => MAC_FOLDERS.filter((folder) => !ports.foldersOff.read().includes(folder));
  const check = async (folder: MacFolder) => {
    if ((await ports.folderAccess(folder)) === "needs_permission") refused.add(folder);
    else refused.delete(folder);
  };
  return {
    /** Whether macOS lets Atlas into every folder left in, asked one at a time so its prompts
     * come one after another; only `asking` (the user's press) may bring a prompt up. */
    async access(asking: boolean): Promise<Access> {
      if (asking) ports.folderAsked(on());
      refused.clear();
      for (const folder of on()) await check(folder);
      return refused.size > 0 ? "needs_permission" : "allowed";
    },
    states(filesOn: boolean): MacFolderState[] {
      const left = on();
      return MAC_FOLDERS.map((folder) => ({
        folder,
        on: left.includes(folder),
        needsPermission: filesOn && left.includes(folder) && refused.has(folder),
      }));
    },
    switch(folder: MacFolder, leftIn: boolean): void {
      const off = ports.foldersOff.read().filter((f) => f !== folder);
      ports.foldersOff.write(leftIn ? off : [...off, folder]);
    },
    /** After a folder switched: macOS asked into it when `ask`; whether any folder is refused. */
    async recheck(folder: MacFolder, ask: boolean): Promise<boolean> {
      refused.delete(folder);
      if (ask) ports.folderAsked([folder]);
      if (ask) await check(folder);
      return refused.size > 0;
    },
  };
}

export type MacConnectors = ReturnType<typeof createMacConnectors>;
