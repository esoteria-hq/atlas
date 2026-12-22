// Local connector switches and native vault selection, bound to main's IPC and this device.
import { app, dialog, shell } from "electron";
import { answer } from "../answer";
import { reopenAppImage } from "../appimage";
import { OPENED_AT_LOGIN } from "../open-at-login";
import { macEdge } from "../../preload/edges/mac";
import { obsidianEdge } from "../../preload/edges/obsidian";
import type { FilesOpenParams } from "../../contract/generated";
import { isMacConnector, type MacConnector, type MacFolder } from "../../preload/bridge";
import { mailAccess } from "../apple-mail/mail";
import { notesAccess, noteStoreDb } from "../apple-notes/notes";
import { chatDb, messagesAccess } from "../imessage/messages";
import { askToControlMessages } from "../imessage/send";
import { type AppsHelper, appsAccess } from "../mac-apps/apps";
import {
  type AnywherePorts,
  hereOnThisMac,
  openOnThisMac,
  readOnThisMac,
} from "../mac-files/anywhere";
import { contactsAccess } from "../mac-contacts/contacts";
import type { SavedFiles } from "../coding-jobs/saved-files";
import { folderAccess } from "../mac-files/folders";
import { folderAsked, foldersOpen } from "../full-disk-access";
import { vaultConnection } from "../obsidian/connection";
import { discoverVaults, obsidianConfigPath } from "../obsidian/discover";
import { answerOnePassword } from "../onepassword/edge";
import { osascript } from "../osascript";
import { openCoachForSettingsUrl } from "../permission-coach/coach-window";
import { createMacConnectors } from "./mac-connectors";
import type { ThisDevice } from "./this-device";

interface DevicePorts {
  read(): ThisDevice;
  write(device: ThisDevice): void;
  switched(): void;
}

/** `anywhere`: Files anywhere on this Mac, for chat's Mac file cards (none off a Mac); `helper`:
 * the Helper, which says whether Apps may drive and see apps here; `jobsSaved`: what coding jobs
 * saved here, for those cards where there is no `anywhere` (Linux). */
export function localConnectors(
  ports: DevicePorts,
  home: string,
  anywhere: AnywherePorts | undefined,
  helper: AppsHelper,
  jobsSaved?: SavedFiles,
) {
  const connectors = createMacConnectors({
    platform: process.platform,
    connectors: {
      read: () => ports.read().connectors.filter(isMacConnector),
      write: (now) => {
        const others = ports.read().connectors.filter((name) => !isMacConnector(name));
        ports.write({ ...ports.read(), connectors: [...now, ...others] });
      },
    },
    foldersOff: {
      read: () => ports.read().foldersOff,
      write: (now) => {
        ports.write({ ...ports.read(), foldersOff: now });
      },
    },
    switched: () => ports.switched(),
    notesAccess: () => notesAccess(osascript, noteStoreDb),
    fullDiskAccess: () => messagesAccess(chatDb),
    appsAccess: () => appsAccess(helper),
    contactsAccess: (asking) => contactsAccess(helper, asking),
    mailAccess: () => mailAccess(osascript),
    messagesAutomation: () => askToControlMessages(osascript),
    folderAccess: (folder) => folderAccess({ home, folder, mayOpen: foldersOpen }),
    folderAsked,
    openExternal: async (url) => {
      if (await openCoachForSettingsUrl(url)) return;
      await shell.openExternal(url);
    },
    reopen: () => {
      const args = process.argv.slice(1).filter((arg) => arg !== OPENED_AT_LOGIN);
      if (!reopenAppImage(process.env, process.execPath, args, process.pid)) app.relaunch({ args });
      app.quit();
    },
  });
  const vault = vaultConnection({
    path: () => ports.read().obsidianVault,
    connected: () => ports.read().connectors.includes("obsidian"),
    chooseFolder: chooseVault,
    discover: () => discoverVaults(obsidianConfigPath(process.platform, process.env, home)),
    remember: (path, connected) => {
      const others = ports.read().connectors.filter((name) => name !== "obsidian");
      const next = {
        ...ports.read(),
        obsidianVault: path,
        connectors: connected ? [...others, "obsidian" as const] : others,
      };
      ports.write(next);
    },
    switched: () => ports.switched(),
  });
  answerOnePassword();
  answer(obsidianEdge, {
    read: () => vault.read(),
    connect: (_event, vaultPath?: string) => vault.connect(vaultPath),
    disconnect: () => vault.disconnect(),
  });
  answer(macEdge, {
    read: () => connectors.read(),
    readQuietly: () => connectors.readQuietly(),
    switchOn: (_event, connector: MacConnector) => connectors.switchOn(connector),
    switchOff: (_event, connector: MacConnector) => connectors.switchOff(connector),
    switchFolder: (_event, folder: MacFolder, on: boolean) => connectors.switchFolder(folder, on),
    openSettings: (_event, connector: MacConnector) => connectors.openSettings(connector),
    reopen: () => connectors.reopen(),
  });
  const filesOn = () => anywhere !== undefined && ports.read().connectors.includes("mac_files");
  answer(macEdge, {
    file: (_event, path: string) =>
      anywhere && filesOn() ? hereOnThisMac(anywhere, path) : (jobsSaved?.here(path) ?? null),
    readFile: (_event, path: string) =>
      anywhere && filesOn() ? readOnThisMac(anywhere, path) : (jobsSaved?.read(path) ?? null),
    openFile: (_event, path: string, how: FilesOpenParams["how"]) =>
      anywhere && filesOn()
        ? openOnThisMac(anywhere, path, how)
        : (jobsSaved?.open(path, how) ?? false),
  });
  return connectors;
}

async function chooseVault(defaultPath?: string): Promise<string | undefined> {
  const choice = await dialog.showOpenDialog({
    title: "Select your Obsidian vault",
    ...(defaultPath !== undefined && { defaultPath }),
    properties: ["openDirectory"],
  });
  return choice.canceled ? undefined : choice.filePaths[0];
}
