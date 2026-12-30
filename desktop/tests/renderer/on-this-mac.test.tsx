// The apps Atlas reaches only on the user's own Mac are tiles on the Connectors page like any
// other.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { FakeComputer } from "./fake-grants";
import { openMainWindow, railTo, pickKind } from "./open-main-window";

function aMac() {
  const computer = new FakeComputer();
  computer.macApps = [{ connector: "apple_notes", on: false, needsPermission: false }];
  return computer;
}

type User = Awaited<ReturnType<typeof openMainWindow>>["user"];

async function openConnectors(computer = aMac(), platform = "darwin") {
  computer.allowAll();
  const opened = await openMainWindow({ computer, platform });
  await railTo(opened.user, /^Connectors/);
  return opened;
}

async function connect(user: User, name: string) {
  await user.type(await screen.findByRole("searchbox", { name: "Search connectors" }), name);
  await user.click(await screen.findByRole("button", { name: `Connect ${name}` }));
  return screen.findByRole("dialog", { name });
}

const drawer = (name: string) => screen.getByRole("dialog", { name });

const access = (name: string) =>
  within(drawer(name)).findByRole("region", { name: "macOS access" });

describe("Connectors → the apps on this Mac", () => {
  it("Apple Notes is a tile on Productivity, and its drawer says what Atlas does there", async () => {
    const { user } = await openConnectors();

    await pickKind(user, /^Productivity/);
    const tile = within(screen.getByRole("region", { name: "Add an app" })).getByRole("article", {
      name: "Apple Notes",
    });
    expect(tile).toHaveTextContent("Your notes, on this Mac");
    await user.click(within(tile).getByRole("button", { name: "Connect Apple Notes" }));

    const notes = await screen.findByRole("dialog", { name: "Apple Notes" });
    expect(notes).toHaveTextContent("Atlas reads your notes on this Mac when it needs them");
    expect(within(notes).getByRole("button", { name: "Turn on Apple Notes" })).toBeEnabled();
    expect(screen.queryByRole("region", { name: "On this Mac" })).toBeNull();
  });

  it("turning Notes on switches it on here, and it is Connected", async () => {
    const computer = aMac();
    const { user } = await openConnectors(computer);

    const notes = await connect(user, "Apple Notes");
    await user.click(within(notes).getByRole("button", { name: "Turn on Apple Notes" }));

    await waitFor(() => expect(computer.macApps[0]?.on).toBe(true));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(
      within(screen.getByRole("region", { name: /^Connected/ })).getByRole("article", {
        name: "Apple Notes",
      }),
    ).toHaveTextContent("Your notes, on this Mac.");
  });

  it("says when macOS doesn't let Atlas into Notes, and opens where to allow it", async () => {
    const computer = aMac();
    computer.macRefuses.add("apple_notes");
    const { user } = await openConnectors(computer);

    const notes = await connect(user, "Apple Notes");
    await user.click(within(notes).getByRole("button", { name: "Turn on Apple Notes" }));

    const group = await access("Apple Notes");
    expect(within(group).getByRole("alert")).toHaveTextContent(
      "Your Mac doesn't let Atlas into Notes yet",
    );
    await user.click(
      within(group).getByRole("button", { name: "Open System Settings for Apple Notes" }),
    );
    expect(computer.macSettingsOpened).toEqual(["apple_notes"]);
  });

  it("one macOS keeps out is fixed on its banner: System Settings, then Check again", async () => {
    const computer = aMac();
    computer.macRefuses.add("apple_notes");
    computer.macApps = [{ connector: "apple_notes", on: true, needsPermission: true }];
    const { user } = await openConnectors(computer);

    const tile = () =>
      screen.getByRole("article", {
        name: /^Apple Notes/,
      });
    const banner = () => screen.getByRole("article", { name: "Apple Notes, needs you" });
    expect(tile()).toHaveAccessibleName("Apple Notes, needs you");
    expect(within(tile()).getByText("Needs Notes access")).toBeInTheDocument();
    expect(banner()).toHaveTextContent(
      /Needs Automation for Notes in System Settings\. Atlas can't read your notes on this Mac until you allow it\./i,
    );
    await user.click(
      within(banner()).getByRole("button", { name: "Open System Settings for Apple Notes" }),
    );
    expect(computer.macSettingsOpened).toEqual(["apple_notes"]);
    expect(banner()).toHaveTextContent(
      "Switch Atlas on for Notes under Automation, then check again.",
    );

    computer.allowMac("apple_notes");
    await user.click(within(banner()).getByRole("button", { name: "Check again" }));
    await waitFor(() => expect(tile()).toHaveAccessibleName("Apple Notes"));
    expect(screen.queryByRole("article", { name: "Apple Notes, needs you" })).toBeNull();
    expect(tile()).toHaveAccessibleDescription("Your notes, on this Mac.");
  });

  it("iMessage macOS keeps out reopens Atlas from its banner once its settings are open", async () => {
    const computer = aMac();
    computer.macRefuses.add("imessage");
    computer.macApps = [{ connector: "imessage", on: true, needsPermission: true }];
    const { user } = await openConnectors(computer);

    const banner = await screen.findByRole("article", { name: "iMessage, needs you" });
    await user.click(
      within(banner).getByRole("button", { name: "Open System Settings for iMessage" }),
    );
    await user.click(within(banner).getByRole("button", { name: "Reopen Atlas" }));
    expect(computer.macSettingsOpened).toEqual(["imessage"]);
    expect(computer.reopened).toBe(1);
  });

  it("the rail counts one macOS keeps out among what needs the rep", async () => {
    const computer = aMac();
    computer.macRefuses.add("apple_notes");
    computer.macApps = [{ connector: "apple_notes", on: true, needsPermission: true }];
    const { user } = await openConnectors(computer);

    const rail = screen.getByRole("navigation", { name: "Atlas" });
    const account = await waitFor(() =>
      within(rail).getByRole("button", {
        name: /account and settings, connectors need a look$/,
      }),
    );
    await user.click(account);
    const menu = await screen.findByRole("menu", { name: "Account and settings" });
    expect(within(menu).getByRole("menuitem", { name: /^Connectors/ })).toHaveTextContent("1");
  });

  it("turning it off switches it off here", async () => {
    const computer = aMac();
    computer.macApps = [{ connector: "apple_notes", on: true, needsPermission: false }];
    const { user } = await openConnectors(computer);

    await user.click(screen.getByRole("button", { name: "Manage Apple Notes" }));
    await user.click(
      within(drawer("Apple Notes")).getByRole("button", { name: "Turn off Apple Notes" }),
    );

    await waitFor(() => expect(computer.macApps[0]?.on).toBe(false));
  });

  it("iMessage waiting on Full Disk Access offers System Settings, then reopening Atlas", async () => {
    const computer = aMac();
    computer.macApps.push({ connector: "imessage", on: false, needsPermission: false });
    computer.macRefuses.add("imessage");
    const { user } = await openConnectors(computer);

    const messages = await connect(user, "iMessage");
    await user.click(within(messages).getByRole("button", { name: "Turn on iMessage" }));

    const group = await access("iMessage");
    expect(within(group).getByRole("alert")).toHaveTextContent(
      "turn on Atlas under Full Disk Access, then reopen Atlas",
    );
    await user.click(
      within(group).getByRole("button", { name: "Open System Settings for iMessage" }),
    );
    await user.click(within(group).getByRole("button", { name: "Reopen Atlas" }));
    expect(computer.macSettingsOpened).toEqual(["imessage"]);
    expect(computer.reopened).toBe(1);
  });

  it("Commands says it only reads, and waiting on Full Disk Access offers System Settings, then reopening Atlas", async () => {
    const computer = aMac();
    computer.macApps.push({ connector: "mac_commands", on: false, needsPermission: false });
    computer.macRefuses.add("mac_commands");
    const { user } = await openConnectors(computer);

    const commands = await connect(user, "Commands");
    expect(commands).toHaveTextContent("can't change, delete or send anything");
    expect(commands).toHaveTextContent("never runs one that deletes files for good");
    await user.click(within(commands).getByRole("button", { name: "Turn on Commands" }));

    const group = await access("Commands");
    expect(within(group).getByRole("alert")).toHaveTextContent("Full Disk Access");
    await user.click(
      within(group).getByRole("button", { name: "Open System Settings for Commands" }),
    );
    await user.click(within(group).getByRole("button", { name: "Reopen Atlas" }));
    expect(computer.macSettingsOpened).toEqual(["mac_commands"]);
    expect(computer.reopened).toBe(1);
  });

  it.each(["darwin", "win32", "linux"])(
    "on %s, Commands is a tile on Engineering, and iMessage stays on Communication",
    async (platform) => {
      const computer = aMac();
      computer.macApps = [
        { connector: "mac_commands", on: false, needsPermission: false },
        { connector: "imessage", on: false, needsPermission: false },
      ];
      const { user } = await openConnectors(computer, platform);
      const toAdd = (kind: RegExp) => within(screen.getByRole("region", { name: kind }));

      await pickKind(user, /^Engineering/);
      expect(toAdd(/^Engineering/).getByRole("article", { name: "Commands" })).toBeVisible();
      expect(toAdd(/^Engineering/).queryByRole("article", { name: "iMessage" })).toBeNull();

      await pickKind(user, /^Communication/);
      expect(toAdd(/^Communication/).getByRole("article", { name: "iMessage" })).toBeVisible();
      expect(toAdd(/^Communication/).queryByRole("article", { name: "Commands" })).toBeNull();
    },
  );

  it("Commands on, its drawer sets Execution on this Mac: Ask every time until changed", async () => {
    const computer = aMac();
    computer.macApps = [{ connector: "mac_commands", on: true, needsPermission: false }];
    const engine = new FakeEngine();
    engine.computers = [{ device_id: "this-mac", name: "Rowan's MacBook Pro", mode: "ask" }];
    computer.allowAll();
    const { user } = await openMainWindow({ computer, platform: "darwin", engine });
    await railTo(user, /^Connectors/);

    expect(await screen.findByRole("article", { name: "Commands" })).toHaveTextContent(
      "Commands on this Mac, and any app's data",
    );
    await user.click(await screen.findByRole("button", { name: "Manage Commands" }));
    expect(drawer("Commands")).toHaveTextContent("When you ask, Atlas runs commands on this Mac.");
    const execution = await within(drawer("Commands")).findByRole("radiogroup", {
      name: "Execution on this Mac",
    });
    expect(within(execution).getByRole("radio", { name: "Ask every time" })).toBeChecked();
    await user.click(within(execution).getByRole("radio", { name: "Always allow" }));

    await waitFor(() => expect(engine.computers[0]?.mode).toBe("always"));
    expect(within(execution).getByRole("radio", { name: "Always allow" })).toBeChecked();
  });

  it("on a PC, Execution on this computer's Never allow runs no command, as there is no sealed box", async () => {
    const computer = aMac();
    computer.macApps = [{ connector: "mac_commands", on: true, needsPermission: false }];
    const engine = new FakeEngine();
    engine.computers = [{ device_id: "this-mac", name: "Rowan's PC", mode: "ask" }];
    const { user } = await openMainWindow({ computer, platform: "win32", engine });
    await railTo(user, /^Connectors/);

    await user.click(await screen.findByRole("button", { name: "Manage Commands" }));
    const execution = await within(drawer("Commands")).findByRole("radiogroup", {
      name: "Execution on this computer",
    });
    expect(
      within(execution).getByRole("radio", { name: "Never allow" }),
    ).toHaveAccessibleDescription("Atlas runs no commands on this PC.");
    expect(drawer("Commands")).not.toHaveTextContent(/macOS|sealed/);
  });

  it("on Windows, Commands' tile names the PC and its Execution setting keeps this computer", async () => {
    const computer = aMac();
    computer.macApps = [{ connector: "mac_commands", on: true, needsPermission: false }];
    const engine = new FakeEngine();
    engine.computers = [{ device_id: "this-mac", name: "Rowan's PC", mode: "ask" }];
    computer.allowAll();
    const { user } = await openMainWindow({ computer, platform: "win32", engine });
    await railTo(user, /^Connectors/);

    expect(await screen.findByRole("article", { name: "Commands" })).toHaveTextContent(
      "Commands on this PC, run as you",
    );
    await user.click(await screen.findByRole("button", { name: "Manage Commands" }));
    expect(
      await within(drawer("Commands")).findByRole("radiogroup", {
        name: "Execution on this computer",
      }),
    ).toBeVisible();
  });

  it("on Linux, Commands runs as the user on this computer, never naming a Mac or macOS", async () => {
    const computer = aMac();
    computer.macApps = [{ connector: "mac_commands", on: true, needsPermission: false }];
    const engine = new FakeEngine();
    engine.computers = [{ device_id: "this-mac", name: "rowan-laptop", mode: "ask" }];
    computer.allowAll();
    const { user } = await openMainWindow({ computer, platform: "linux", engine });
    await railTo(user, /^Connectors/);

    expect(await screen.findByRole("article", { name: "Commands" })).toHaveTextContent(
      "Commands on this computer, run as you",
    );
    await user.click(await screen.findByRole("button", { name: "Manage Commands" }));
    const execution = await within(drawer("Commands")).findByRole("radiogroup", {
      name: "Execution on this computer",
    });
    expect(
      within(execution).getByRole("radio", { name: "Never allow" }),
    ).toHaveAccessibleDescription("Atlas runs no commands on this computer.");
    expect(drawer("Commands")).not.toHaveTextContent(/Mac|sealed|WhatsApp|System Settings/);
  });

  it("on a PC, Apps that couldn't be switched on says so of this computer, never a Mac", async () => {
    const computer = aMac();
    computer.macApps = [{ connector: "mac_apps", on: false, needsPermission: false }];
    computer.allowAll();
    const mac = computer.bridge.mac;
    const { user } = await openMainWindow({
      computer,
      platform: "win32",
      bridge: {
        mac: {
          ...mac,
          switchOn: async () => {
            throw new Error("main didn't answer");
          },
        },
      },
    });
    await railTo(user, /^Connectors/);

    const apps = await connect(user, "Apps");
    expect(apps).toHaveTextContent("Atlas works in an app on this PC");
    await user.click(within(apps).getByRole("button", { name: "Turn on Apps" }));

    expect(await within(apps).findByText(/couldn't change that/)).toHaveTextContent(
      "Atlas couldn't change that on this computer. Try again.",
    );
    expect(apps).not.toHaveTextContent(/Mac|macOS/);
  });

  it("Apps is off until switched on, and waiting on Accessibility offers System Settings, then reopening Atlas", async () => {
    const computer = aMac();
    computer.macApps.push({ connector: "mac_apps", on: false, needsPermission: false });
    computer.macRefuses.add("mac_apps");
    const { user } = await openConnectors(computer);

    const apps = await connect(user, "Apps");
    expect(apps).toHaveTextContent("it doesn't take your screen or move your cursor");
    expect(apps).toHaveTextContent("stops and asks you before it deletes anything");
    await user.click(within(apps).getByRole("button", { name: "Turn on Apps" }));

    const group = await access("Apps");
    expect(within(group).getByRole("alert")).toHaveTextContent(
      "Accessibility and under Screen Recording",
    );
    await user.click(within(group).getByRole("button", { name: "Open System Settings for Apps" }));
    await user.click(within(group).getByRole("button", { name: "Reopen Atlas" }));
    expect(computer.macSettingsOpened).toEqual(["mac_apps"]);
    expect(computer.reopened).toBe(1);
    expect(computer.macApps.find((app) => app.connector === "mac_apps")?.on).toBe(true);
  });

  it("Files lists its four folders, each read until the rep leaves it out", async () => {
    const computer = aMac();
    computer.addFiles();
    const { user } = await openConnectors(computer);

    const files = await connect(user, "Files");
    expect(files).toHaveTextContent(
      "Atlas finds, reads, opens and changes files anywhere on this Mac",
    );
    for (const name of ["Desktop", "Documents", "Downloads", "iCloud Drive"]) {
      expect(within(files).getByRole("switch", { name: `Read ${name}` })).toHaveAttribute(
        "aria-checked",
        "true",
      );
    }
  });

  it("says Files reaches any file on this Mac when the rep asks, and the folders are the wiki's", async () => {
    const computer = aMac();
    computer.addFiles();
    const { user } = await openConnectors(computer);

    const files = await connect(user, "Files");
    expect(files).toHaveTextContent("never where your passwords are kept");
    expect(files).toHaveTextContent("goes to the Trash");
    const folders = within(files).getByRole("list", { name: "Folders Atlas reads" });
    expect(folders.previousElementSibling).toHaveTextContent(
      "Atlas also reads these folders on its own",
    );
  });

  it("says which folders macOS keeps Atlas out of, and opens Files and Folders", async () => {
    const computer = aMac();
    computer.addFiles();
    computer.macFolderRefuses.add("documents");
    const { user } = await openConnectors(computer);

    const files = await connect(user, "Files");
    await user.click(within(files).getByRole("button", { name: "Turn on Files" }));

    const group = await access("Files");
    const alert = within(group).getByRole("alert");
    expect(alert).toHaveTextContent("Your Mac doesn't let Atlas into Documents yet");
    expect(alert).toHaveTextContent("under Files and Folders");
    await user.click(within(group).getByRole("button", { name: "Open System Settings for Files" }));
    expect(computer.macSettingsOpened).toEqual(["mac_files"]);
  });

  it("leaving a folder out switches it off here, and it no longer waits on macOS", async () => {
    const computer = aMac();
    computer.macFolderRefuses.add("downloads");
    computer.addFiles({ on: true });
    const { user } = await openConnectors(computer);

    await user.click(screen.getByRole("button", { name: "Manage Files" }));
    const files = drawer("Files");
    await within(files).findByRole("alert");
    await user.click(within(files).getByRole("switch", { name: "Read Downloads" }));

    await waitFor(() =>
      expect(within(files).getByRole("switch", { name: "Read Downloads" })).toHaveAttribute(
        "aria-checked",
        "false",
      ),
    );
    expect(computer.macFoldersOff).toEqual(["downloads"]);
    expect(within(files).queryByRole("alert")).toBeNull();
  });

  it("isn't shown on a computer with no such apps", async () => {
    const computer = aMac();
    computer.macApps = [];
    await openConnectors(computer, "win32");

    await screen.findByRole("region", { name: "Add an app" });
    expect(screen.queryByRole("article", { name: "Apple Notes" })).toBeNull();
    expect(screen.queryByRole("article", { name: "iMessage" })).toBeNull();
  });
});
