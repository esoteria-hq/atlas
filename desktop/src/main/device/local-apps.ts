// Native device handlers: Mac apps, cross-platform Obsidian and Apps (any app driven through the
// Helper), each reached only when the device is asked.
import { MAC_FOLDERS } from "../../preload/bridge";
import { appleMail } from "../apple-mail/mail";
import { appleNotes, noteStoreDb } from "../apple-notes/notes";
import { codingToolSetup } from "../coding-tool-setup/setup";
import { chatDb, imessages } from "../imessage/messages";
import { textSender } from "../imessage/send";
import { macContacts, namesFor } from "../mac-contacts/contacts";
import { sipsToJpeg, textFiles } from "../imessage/attachments";
import { type AppsHelper, macApps } from "../mac-apps/apps";
import { atlasAttachments, textStager } from "../imessage/stage";
import { type AnywherePorts, macFilesAnywhere } from "../mac-files/anywhere";
import { macFileChanges } from "../mac-files/changes";
import { type DesktopOpenPorts, desktopFileOpen } from "../mac-files/desktop-open";
import { hasSandboxExec, type CommandPorts, macCommands, runProcess } from "../mac-commands/run";
import { macFiles } from "../mac-files/files";
import { folderAccess } from "../mac-files/folders";
import { foldersOpen } from "../full-disk-access";
import {
  anywhereSpotlight,
  downloadFromICloud,
  notDownloaded,
  spotlight,
} from "../mac-files/spotlight";
import { obsidian } from "../obsidian/notes";
import { osascript } from "../osascript";
import type { DeviceHandlers } from "./asks";
import type { ThisDevice } from "./this-device";

/** Files anywhere on this Mac, for chat's asks and its cards: `accountHome` is the macOS
 * account's own home (`AnywherePorts`); `atlasFolders` are Atlas's own folders (its app data),
 * off-limits with where passwords are kept; `finder` puts a file on the screen and in the Trash
 * (Electron's shell). */
export function anywherePorts(
  device: () => ThisDevice,
  home: string,
  accountHome: string,
  atlasFolders: readonly string[],
  finder: Pick<AnywherePorts, "open" | "trash">,
): AnywherePorts {
  return {
    home,
    accountHome,
    volumes: "/Volumes",
    atlasFolders: () => atlasFolders,
    vaults: () => vaultsOf(device()),
    spotlight: anywhereSpotlight(),
    notDownloaded: (paths) => notDownloaded(paths),
    download: (real) => downloadFromICloud(real),
    ...finder,
    access: (folder) => folderAccess({ home, folder, mayOpen: foldersOpen }),
  };
}

/** `anywhere`: Files anywhere on this Mac (`anywherePorts`); `commands`: what Commands' box needs
 * beyond the home folder (`CommandPorts`); on a Mac only. `helper`: the Helper, which drives Apps
 * on a Mac or Windows (its Windows build answers `unknown_command` until it can). `shell`:
 * commands that change the computer, on a Mac, Windows or Linux (`mac-commands/shell.ts`), and
 * coding jobs on a Mac and on Linux (`coding-jobs/jobs.ts`). `codeTools`: Atlas Code workspace
 * tools (`code.*`, `code-tools/runner.ts`). */
export function localApps(
  device: () => ThisDevice,
  home: string,
  anywhere?: AnywherePorts,
  commands?: Pick<CommandPorts, "user" | "accountHome" | "atlasFolders" | "scratchRoot">,
  helper?: AppsHelper,
  shell?: Partial<DeviceHandlers>,
  desktopOpen?: DesktopOpenPorts,
  codeTools?: Partial<DeviceHandlers>,
): Partial<DeviceHandlers> {
  return {
    ...shell,
    ...codeTools,
    ...obsidian({
      vault: () => (device().connectors.includes("obsidian") ? device().obsidianVault : undefined),
    }),
    ...(helper ? macApps(helper) : {}),
    ...(process.platform !== "darwin" && desktopOpen ? desktopFileOpen(desktopOpen) : {}),
    ...(process.platform === "darwin"
      ? {
          ...appleNotes(osascript, noteStoreDb),
          ...appleMail(osascript),
          ...imessages({
            open: chatDb,
            now: () => new Date(),
            home,
            names: (handles) =>
              helper && device().connectors.includes("mac_contacts")
                ? namesFor(helper, handles)
                : Promise.resolve({}),
          }),
          ...(helper ? macContacts({ helper }) : {}),
          ...textFiles({ open: chatDb, home, toJpeg: sipsToJpeg }),
          ...textStager({ folder: atlasAttachments(home) }),
          ...textSender({
            open: chatDb,
            run: osascript,
            folder: atlasAttachments(home),
            home,
            now: () => new Date(),
            wait: (ms) => new Promise((resolve) => setTimeout(resolve, ms)),
          }),
          ...macFiles({
            home,
            excludedRoots: () => vaultsOf(device()),
            foldersOn: () => MAC_FOLDERS.filter((folder) => !device().foldersOff.includes(folder)),
            foldersOpen,
            spotlight: spotlight(),
            notDownloaded: (paths) => notDownloaded(paths),
          }),
          ...(anywhere ? { ...macFilesAnywhere(anywhere), ...macFileChanges(anywhere) } : {}),
          ...codingToolSetup({ home, env: process.env }),
          ...(commands ? macCommands({ ...commands, home, run: runProcess, hasSandboxExec }) : {}),
        }
      : {}),
  };
}

function vaultsOf(device: ThisDevice): string[] {
  return device.obsidianVault ? [device.obsidianVault] : [];
}
