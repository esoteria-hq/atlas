// The apps Atlas reaches on this Mac.
import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it, vi } from "vitest";
import { createMacConnectors, type MacConnectorPorts } from "../../src/main/device/mac-connectors";
import {
  helloOf,
  platformSaid,
  readThisDevice,
  writeThisDevice,
} from "../../src/main/device/this-device";
import type { MacConnectorState, MacFolder } from "../../src/preload/bridge";

const fresh = () => join(mkdtempSync(join(tmpdir(), "atlas-device-")), ".atlas", "device.json");

describe("this Device", () => {
  it("is given an id once, and keeps it and its switches across a relaunch", () => {
    const path = fresh();
    const first = readThisDevice(path, () => "id-1", "win32");
    writeThisDevice({ ...first, connectors: ["apple_notes"] }, path);

    expect(first).toEqual({
      deviceId: "id-1",
      connectors: [],
      foldersOff: [],
      macRoute: false,
      glancesDefaulted: false,
    });
    expect(readThisDevice(path, () => "id-2", "win32")).toEqual({
      deviceId: "id-1",
      connectors: ["apple_notes"],
      foldersOff: [],
      macRoute: false,
      glancesDefaulted: false,
    });
  });

  it("keeps routing through this Mac off until it is switched on, and on across a relaunch", () => {
    const path = fresh();
    const first = readThisDevice(path, () => "id-1", "darwin");
    expect(first.macRoute).toBe(false);

    writeThisDevice({ ...first, macRoute: true }, path);

    expect(readThisDevice(path, () => "id-2").macRoute).toBe(true);
  });

  it("tells the engine which kind of computer it is: a Mac, a Windows PC or a Linux one", () => {
    expect(platformSaid("darwin")).toBe("macos");
    expect(platformSaid("win32")).toBe("windows");
    expect(platformSaid("linux")).toBe("linux");
  });

  it("says the Mac route in its hello only when it is on, so an older engine takes the hello", () => {
    const device = readThisDevice(fresh(), () => "id-1", "darwin");
    const said = (macRoute: boolean) =>
      helloOf(
        { ...device, macRoute },
        { name: "Dana's Mac", platform: "macos", timezone: null },
        () => false,
      );

    expect(said(false)).toEqual({
      device_id: "id-1",
      name: "Dana's Mac",
      platform: "macos",
      connectors: ["mac_files", "mac_glances"],
      timezone: null,
      files_open: [],
    });
    expect(said(true)).toMatchObject({ mac_route: true });
  });

  it("says in its hello which folders left in for Files macOS lets Atlas open, only with Files on", () => {
    const device = readThisDevice(fresh(), () => "id-1", "darwin");
    const said = { name: "Dana's Mac", platform: "macos" as const, timezone: null };
    const opens = (folder: MacFolder) => folder === "documents" || folder === "icloud_drive";

    expect(helloOf(device, said, opens)).toMatchObject({ files_open: ["documents"] });
    expect(helloOf(device, said, () => false)).toMatchObject({ files_open: [] });
    expect(helloOf({ ...device, connectors: [] }, said, opens)).not.toHaveProperty("files_open");
  });

  it("a new Mac starts with Files and Glances on, and Desktop, Documents and Downloads in", () => {
    const mac = readThisDevice(fresh(), () => "id-1", "darwin");
    const pc = readThisDevice(fresh(), () => "id-2", "win32");

    expect(mac).toEqual({
      deviceId: "id-1",
      connectors: ["mac_files", "mac_glances"],
      foldersOff: ["icloud_drive"],
      macRoute: false,
      glancesDefaulted: true,
    });
    expect(pc).toEqual({
      deviceId: "id-2",
      connectors: [],
      foldersOff: [],
      macRoute: false,
      glancesDefaulted: false,
    });
  });

  it("a PC kept from before keeps Glances off until the user switches it on", () => {
    const before = fresh();
    readThisDevice(before, () => "id-5", "win32");
    writeFileSync(before, JSON.stringify({ device_id: "id-5", connectors: ["mac_apps"] }));

    expect(readThisDevice(before, () => "id-6", "win32").connectors).toEqual(["mac_apps"]);
    expect(readThisDevice(before, () => "id-6", "win32").connectors).toEqual(["mac_apps"]);
  });

  it("a Mac kept before Glances started on gets it once; turned off after, it stays off", () => {
    const before = fresh();
    readThisDevice(before, () => "id-3", "win32");
    writeFileSync(before, JSON.stringify({ device_id: "id-3", connectors: ["apple_notes"] }));

    const updated = readThisDevice(before, () => "id-4", "darwin");
    expect(updated.connectors).toEqual(["apple_notes", "mac_glances"]);
    expect(readThisDevice(before, () => "id-4", "darwin")).toEqual(updated);

    writeThisDevice({ ...updated, connectors: ["apple_notes"] }, before);
    expect(readThisDevice(before, () => "id-4", "darwin").connectors).toEqual(["apple_notes"]);
  });

  it("remembers the folders switched off for Files, and none it doesn't know", () => {
    const path = fresh();
    const first = readThisDevice(path, () => "id-1", "win32");
    writeThisDevice({ ...first, connectors: ["mac_files"], foldersOff: ["downloads"] }, path);

    expect(readThisDevice(path, () => "id-2", "win32")).toEqual({
      deviceId: "id-1",
      connectors: ["mac_files"],
      foldersOff: ["downloads"],
      macRoute: false,
      glancesDefaulted: false,
    });
    writeFileSync(path, JSON.stringify({ device_id: "id-1", folders_off: ["downloads", "music"] }));
    expect(readThisDevice(path, () => "id-3").foldersOff).toEqual(["downloads"]);
  });

  it("an unreadable file, or an app it doesn't know, counts for nothing", () => {
    const path = fresh();
    readThisDevice(path, () => "id-1", "win32");
    writeFileSync(path, JSON.stringify({ device_id: "id-1", connectors: ["apple_notes", "fax"] }));
    expect(readThisDevice(path, () => "id-2", "win32")).toEqual({
      deviceId: "id-1",
      connectors: ["apple_notes"],
      foldersOff: [],
      macRoute: false,
      glancesDefaulted: false,
    });
    writeFileSync(path, "{ not json");
    expect(readThisDevice(path, () => "id-3").deviceId).toBe("id-3");
  });

  it("a field an older app saved in another shape counts for nothing", () => {
    const path = fresh();
    readThisDevice(path, () => "id-0", "win32");
    writeFileSync(
      path,
      JSON.stringify({
        device_id: "id-1",
        obsidian_vault: 7,
        connectors: "imessage",
        folders_off: { downloads: true },
        mac_route: "yes",
      }),
    );
    expect(readThisDevice(path, () => "id-2", "win32")).toEqual({
      deviceId: "id-1",
      connectors: [],
      foldersOff: [],
      macRoute: false,
      glancesDefaulted: false,
    });
    for (const contents of ["null", '["id-1"]', JSON.stringify({ device_id: 7 })]) {
      writeFileSync(path, contents);
      expect(readThisDevice(path, () => "id-3").deviceId).toBe("id-3");
    }
  });
});

function mac(
  notes: "allowed" | "needs_permission" = "allowed",
  messages: "allowed" | "needs_permission" = "allowed",
  apps: "allowed" | "needs_permission" = "allowed",
  contacts: "allowed" | "needs_permission" = "allowed",
) {
  let saved: string[] = [];
  let foldersOff: MacFolder[] = [];
  const refused = new Set<MacFolder>();
  const opened: string[] = [];
  const ports: MacConnectorPorts = {
    platform: "darwin",
    connectors: { read: () => saved as never, write: (now) => (saved = [...now]) },
    foldersOff: { read: () => foldersOff, write: (now) => (foldersOff = [...now]) },
    switched: vi.fn(),
    notesAccess: vi.fn(async () => notes),
    fullDiskAccess: vi.fn(() => messages),
    appsAccess: vi.fn(async () => apps),
    contactsAccess: vi.fn<(asking: boolean) => Promise<typeof contacts>>(async () => contacts),
    mailAccess: vi.fn(async () => "allowed" as const),
    messagesAutomation: vi.fn(async () => undefined),
    folderAccess: vi.fn(async (folder: MacFolder) =>
      refused.has(folder) ? ("needs_permission" as const) : ("allowed" as const),
    ),
    folderAsked: vi.fn(),
    openExternal: async (url) => {
      opened.push(url);
    },
    reopen: vi.fn(),
  };
  return {
    connectors: createMacConnectors(ports),
    ports,
    opened,
    refused,
    saved: () => saved,
    foldersOff: () => foldersOff,
  };
}

const ALL_FOLDERS_ON = [
  { folder: "desktop", on: true, needsPermission: false },
  { folder: "documents", on: true, needsPermission: false },
  { folder: "downloads", on: true, needsPermission: false },
  { folder: "icloud_drive", on: true, needsPermission: false },
];

describe("the apps on this Mac", () => {
  it("lists Apple Notes, iMessage, Files, Commands, Apps, Full-screen control, Contacts and Mail, switched off until the user switches them on", async () => {
    expect(await mac().connectors.read()).toEqual([
      { connector: "apple_notes", on: false, needsPermission: false },
      { connector: "imessage", on: false, needsPermission: false },
      { connector: "mac_files", on: false, needsPermission: false, folders: ALL_FOLDERS_ON },
      { connector: "mac_commands", on: false, needsPermission: false },
      { connector: "mac_apps", on: false, needsPermission: false },
      { connector: "mac_screen_control", on: false, needsPermission: false },
      { connector: "mac_contacts", on: false, needsPermission: false },
      { connector: "apple_mail", on: false, needsPermission: false },
    ]);
  });

  it("switching Contacts on shows macOS's prompt; reading it again only looks", async () => {
    const { connectors, ports, opened } = mac("allowed", "allowed", "allowed", "needs_permission");

    const states = await connectors.switchOn("mac_contacts");
    await connectors.read();

    expect(states.find((state) => state.connector === "mac_contacts")).toEqual({
      connector: "mac_contacts",
      on: true,
      needsPermission: true,
    });
    expect(vi.mocked(ports.contactsAccess).mock.calls).toEqual([[true], [false]]);
    expect(opened).toEqual([]);
  });

  it("switching Apps on without Accessibility or Screen Recording opens Accessibility, and reads allowed once both are on", async () => {
    const { connectors, ports, opened, saved } = mac("allowed", "allowed", "needs_permission");

    const apps = (await connectors.switchOn("mac_apps")).find(
      (state) => state.connector === "mac_apps",
    );

    expect(apps).toEqual({ connector: "mac_apps", on: true, needsPermission: true });
    expect(saved()).toEqual(["mac_apps"]);
    expect(ports.switched).toHaveBeenCalledTimes(1);
    expect(opened).toEqual([
      "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility",
    ]);
    vi.mocked(ports.appsAccess).mockResolvedValue("allowed");
    const now = (await connectors.read()).find((state) => state.connector === "mac_apps");
    expect(now?.needsPermission).toBe(false);
  });

  it("switching Commands on without Full Disk Access opens where to turn it on, so other apps' data can be read", async () => {
    const { connectors, ports, opened, saved } = mac("allowed", "needs_permission");

    const commands = (await connectors.switchOn("mac_commands")).find(
      (state) => state.connector === "mac_commands",
    );

    expect(commands).toEqual({ connector: "mac_commands", on: true, needsPermission: true });
    expect(saved()).toEqual(["mac_commands"]);
    expect(ports.switched).toHaveBeenCalledTimes(1);
    expect(opened).toEqual([
      "x-apple.systempreferences:com.apple.preference.security?Privacy_AllFiles",
    ]);
  });

  it("switching Notes on remembers it, tells the engine and asks macOS for permission", async () => {
    const { connectors, ports, saved } = mac();

    expect((await connectors.switchOn("apple_notes"))[0]).toEqual({
      connector: "apple_notes",
      on: true,
      needsPermission: false,
    });
    expect(saved()).toEqual(["apple_notes"]);
    expect(ports.switched).toHaveBeenCalledTimes(1);
    expect(ports.notesAccess).toHaveBeenCalledTimes(1);
  });

  it("a refused permission shows until macOS allows it, and opens where to allow it", async () => {
    const { connectors, ports, opened } = mac("needs_permission");
    await connectors.switchOn("apple_notes");

    expect((await connectors.read())[0]).toEqual({
      connector: "apple_notes",
      on: true,
      needsPermission: true,
    });
    await connectors.openSettings("apple_notes");
    expect(opened).toEqual([
      "x-apple.systempreferences:com.apple.preference.security?Privacy_Automation",
    ]);
    vi.mocked(ports.notesAccess).mockResolvedValue("allowed");
    expect((await connectors.read())[0]).toEqual({
      connector: "apple_notes",
      on: true,
      needsPermission: false,
    });
  });

  it("switching iMessage on without Full Disk Access opens where to turn it on, then a reopen", async () => {
    const { connectors, ports, opened } = mac("allowed", "needs_permission");

    expect((await connectors.switchOn("imessage"))[1]).toEqual({
      connector: "imessage",
      on: true,
      needsPermission: true,
    });
    expect(opened).toEqual([
      "x-apple.systempreferences:com.apple.preference.security?Privacy_AllFiles",
    ]);
    expect(ports.messagesAutomation).toHaveBeenCalledTimes(1);
    vi.mocked(ports.fullDiskAccess).mockReturnValue("allowed");
    expect((await connectors.read())[1]?.needsPermission).toBe(false);
    expect(ports.messagesAutomation).toHaveBeenCalledTimes(1);
    connectors.reopen();
    expect(ports.reopen).toHaveBeenCalledTimes(1);
  });

  it("switching iMessage on with Full Disk Access already allowed opens nothing", async () => {
    const { connectors, opened } = mac();

    await connectors.switchOn("imessage");

    expect(opened).toEqual([]);
  });

  it("switching off forgets it and tells the engine", async () => {
    const { connectors, ports, saved } = mac();
    await connectors.switchOn("apple_notes");

    await connectors.switchOff("apple_notes");

    expect(saved()).toEqual([]);
    expect(ports.switched).toHaveBeenCalledTimes(2);
  });

  it("Linux has Commands, Apps and Full-screen control, probing helper availability without opening macOS settings", async () => {
    const { ports, opened } = mac("allowed", "allowed", "allowed");
    const linux = createMacConnectors({ ...ports, platform: "linux" });

    expect(await linux.read()).toEqual([
      { connector: "mac_commands", on: false, needsPermission: false },
      { connector: "mac_apps", on: false, needsPermission: false },
      { connector: "mac_screen_control", on: false, needsPermission: false },
    ]);
    expect(
      (await linux.switchOn("mac_commands")).find((s) => s.connector === "mac_commands"),
    ).toEqual({ connector: "mac_commands", on: true, needsPermission: false });
    expect((await linux.switchOn("mac_apps")).find((s) => s.connector === "mac_apps")).toEqual({
      connector: "mac_apps",
      on: true,
      needsPermission: false,
    });
    expect(ports.fullDiskAccess).not.toHaveBeenCalled();
    expect(ports.appsAccess).toHaveBeenCalled();
    expect(opened).toEqual([]);
  });

  it("on Linux, Apps marks needsPermission when X11/AT-SPI2 is unavailable and opens no macOS URL", async () => {
    const { ports, opened } = mac("allowed", "allowed", "needs_permission");
    const linux = createMacConnectors({ ...ports, platform: "linux" });

    expect((await linux.switchOn("mac_apps")).find((s) => s.connector === "mac_apps")).toEqual({
      connector: "mac_apps",
      on: true,
      needsPermission: true,
    });
    await linux.openSettings("mac_apps");
    expect(opened).toEqual([]);

    vi.mocked(ports.appsAccess).mockResolvedValue("allowed");
    expect((await linux.read()).find((s) => s.connector === "mac_apps")).toEqual({
      connector: "mac_apps",
      on: true,
      needsPermission: false,
    });
  });

  it("Windows has Commands, Apps and Full-screen control, with no permission to grant", async () => {
    const { ports, opened } = mac();
    const windows = createMacConnectors({ ...ports, platform: "win32" });

    expect((await windows.read()).map((state) => state.connector)).toEqual([
      "mac_commands",
      "mac_apps",
      "mac_screen_control",
    ]);
    expect(
      (await windows.switchOn("mac_commands")).find((s) => s.connector === "mac_commands"),
    ).toMatchObject({ on: true, needsPermission: false });
    expect(
      (await windows.switchOn("mac_apps")).find((s) => s.connector === "mac_apps"),
    ).toMatchObject({ on: true, needsPermission: false });
    expect(opened).toEqual([]);
  });

  it("on Windows, Apps switched on while the Helper can't answer yet is on, never waiting on macOS", async () => {
    const { ports, opened } = mac("allowed", "allowed", "needs_permission");
    const windows = createMacConnectors({ ...ports, platform: "win32" });

    expect(
      (await windows.switchOn("mac_apps")).find((s) => s.connector === "mac_apps"),
    ).toMatchObject({ on: true, needsPermission: false });
    expect((await windows.read()).find((s) => s.connector === "mac_apps")).toMatchObject({
      on: true,
      needsPermission: false,
    });
    expect(opened).toEqual([]);
  });
});

describe("Files on this Mac", () => {
  const files = (states: MacConnectorState[]) => states.find((s) => s.connector === "mac_files");

  it("switching Files on remembers it, tells the engine and asks macOS into each folder left on", async () => {
    const { connectors, ports, saved } = mac();
    await connectors.switchFolder("downloads", false);

    const now = files(await connectors.switchOn("mac_files"));

    expect(now?.on).toBe(true);
    expect(saved()).toEqual(["mac_files"]);
    expect(ports.switched).toHaveBeenCalledTimes(3);
    expect(vi.mocked(ports.folderAccess).mock.calls.map(([folder]) => folder)).toEqual([
      "desktop",
      "documents",
      "icloud_drive",
    ]);
    expect(vi.mocked(ports.folderAsked).mock.calls).toEqual([
      [["desktop", "documents", "icloud_drive"]],
    ]);
  });

  it("reading Files never marks a folder as asked for: only the user's press does", async () => {
    const { connectors, ports } = mac();
    await connectors.switchOn("mac_files");
    vi.mocked(ports.folderAsked).mockClear();

    await connectors.read();

    expect(ports.folderAsked).not.toHaveBeenCalled();
  });

  // macOS shows a folder's prompt once: one refused before gets none, so its page opens.
  it("a folder macOS keeps Atlas out of shows until it's allowed, and opens Files and Folders", async () => {
    const { connectors, refused, opened } = mac();
    refused.add("documents");

    const waiting = files(await connectors.switchOn("mac_files"));

    expect(waiting?.needsPermission).toBe(true);
    expect(waiting?.folders?.[1]).toEqual({
      folder: "documents",
      on: true,
      needsPermission: true,
    });
    expect(opened).toEqual([
      "x-apple.systempreferences:com.apple.preference.security?Privacy_FilesAndFolders",
    ]);
    refused.delete("documents");
    expect(files(await connectors.read())).toEqual({
      connector: "mac_files",
      on: true,
      needsPermission: false,
      folders: ALL_FOLDERS_ON,
    });
  });

  // System Settings lists Atlas for a folder only once macOS has asked, so the tile's key asks
  // macOS first.
  it("Files' Open settings asks macOS into the folders, and opens System Settings only if one stays refused", async () => {
    const { connectors, ports, refused, opened } = mac();
    await connectors.switchOn("mac_files");
    vi.mocked(ports.folderAsked).mockClear();

    await connectors.openSettings("mac_files");

    expect(vi.mocked(ports.folderAsked)).toHaveBeenCalledWith([
      "desktop",
      "documents",
      "downloads",
      "icloud_drive",
    ]);
    expect(opened).toEqual([]);

    refused.add("downloads");
    await connectors.openSettings("mac_files");

    expect(opened).toEqual([
      "x-apple.systempreferences:com.apple.preference.security?Privacy_FilesAndFolders",
    ]);
  });

  it("a folder switched off is remembered and told to the engine, and no longer waits on macOS", async () => {
    const { connectors, ports, refused, foldersOff } = mac();
    refused.add("downloads");
    await connectors.switchOn("mac_files");

    const now = files(await connectors.switchFolder("downloads", false));

    expect(foldersOff()).toEqual(["downloads"]);
    expect(ports.switched).toHaveBeenCalledTimes(3);
    expect(now?.needsPermission).toBe(false);
    expect(now?.folders?.[2]).toEqual({ folder: "downloads", on: false, needsPermission: false });
  });

  it("a folder switched back on asks macOS into it", async () => {
    const { connectors, ports, refused, foldersOff } = mac();
    await connectors.switchFolder("downloads", false);
    await connectors.switchOn("mac_files");
    refused.add("downloads");
    vi.mocked(ports.folderAccess).mockClear();

    const now = files(await connectors.switchFolder("downloads", true));

    expect(foldersOff()).toEqual([]);
    expect(vi.mocked(ports.folderAccess)).toHaveBeenCalledWith("downloads");
    expect(vi.mocked(ports.folderAsked)).toHaveBeenLastCalledWith(["downloads"]);
    expect(now?.needsPermission).toBe(true);
  });

  // macOS answers a folder's prompt after the press told the engine of the switch, so the engine
  // hears again.
  it("tells the engine again once macOS has answered for the folders the user pressed for", async () => {
    const { connectors, ports } = mac();
    const toldLast = () => Math.max(...vi.mocked(ports.switched).mock.invocationCallOrder);
    const askedLast = () => Math.max(...vi.mocked(ports.folderAccess).mock.invocationCallOrder);

    await connectors.switchOn("mac_files");
    expect(toldLast()).toBeGreaterThan(askedLast());

    await connectors.switchFolder("downloads", false);
    await connectors.switchFolder("downloads", true);
    expect(toldLast()).toBeGreaterThan(askedLast());

    await connectors.openSettings("mac_files");
    expect(toldLast()).toBeGreaterThan(askedLast());
  });

  it("tells the engine when a page read finds macOS let Atlas into a folder since", async () => {
    const { connectors, ports, refused } = mac();
    refused.add("documents");
    await connectors.switchOn("mac_files");
    vi.mocked(ports.switched).mockClear();

    refused.delete("documents");
    await connectors.read();

    expect(ports.switched).toHaveBeenCalled();
  });

  it("finds a folder macOS took Atlas out of since, each time the page reads", async () => {
    const { connectors, refused } = mac();
    await connectors.switchOn("mac_files");
    refused.add("icloud_drive");

    expect(files(await connectors.read())?.folders?.[3]?.needsPermission).toBe(true);
  });
});
