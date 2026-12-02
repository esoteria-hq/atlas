// Settings › This Mac, a Mac's: every permission macOS gives Atlas, in Permissions and Apps, each
// with its one line and either its ask or Allowed with Change (System Settings, the only place a
// permission turns off). Opening it asks macOS nothing. Open Atlas at login is Voice and keys'.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { MacConnector } from "../../src/preload/bridge";
import { FakeComputer } from "./fake-grants";
import { openMainWindow, settingsTo } from "./open-main-window";

const APPS: MacConnector[] = ["mac_contacts", "apple_notes", "apple_mail", "imessage"];

async function openPermissions(computer = new FakeComputer(), platform = "darwin") {
  computer.macApps = APPS.map((connector) => ({ connector, on: false, needsPermission: false }));
  const login = { on: true };
  const page = await openMainWindow({
    computer,
    platform,
    bridge: {
      openAtLogin: {
        read: async () => login.on,
        set: async (to: boolean) => (login.on = to),
      },
    },
  });
  await settingsTo(page.user, "This Mac");
  await screen.findByRole("list", { name: "Permissions" });
  return { ...page, computer };
}

const rowOf = (list: string, title: string): HTMLElement => {
  const row = within(screen.getByRole("list", { name: list }))
    .getAllByRole("listitem")
    .find((item) => item.querySelector("b")?.textContent === title);
  if (!row) throw new Error(`No ${title} row`);
  return row;
};

describe("Settings › This Mac", () => {
  it("lists every permission on this Mac, each with its line, and asks macOS nothing on opening", async () => {
    const computer = new FakeComputer();
    computer.allowAll();
    computer.states.full_disk_access = "prompt";
    await openPermissions(computer);

    const titles = within(screen.getByRole("list", { name: "Permissions" }))
      .getAllByRole("listitem")
      .map((item) => item.querySelector("b")?.textContent);
    expect(titles).toEqual([
      "Microphone",
      "Accessibility",
      "Input Monitoring",
      "Screen Recording",
      "Meeting audio",
      "Calls in your browser",
      "Files and folders",
      "Full Disk Access",
    ]);
    expect(rowOf("Permissions", "Meeting audio")).toHaveTextContent(
      "Hears the other people on a call you record.",
    );
    expect(rowOf("Permissions", "Files and folders")).toHaveTextContent(
      "Lets Atlas find a file in the folders Files reads, like Desktop and Documents.",
    );
    expect(rowOf("Permissions", "Full Disk Access")).toHaveTextContent(
      "Lets Atlas read your texts and look things up in your other apps.",
    );
    expect(computer.asked).toEqual([]);
  });

  // Live 2026-11-07 every row waited seconds on the browsers' Automation, which only calls in the
  // browser needs.
  it("the other rows say Allowed while calls in the browser are still being read", async () => {
    const computer = new FakeComputer();
    computer.allowAll();
    computer.browserCallsHang = true;
    await openPermissions(computer);

    await waitFor(() =>
      expect(
        within(rowOf("Permissions", "Accessibility")).getByText("Allowed"),
      ).toBeInTheDocument(),
    );
    expect(
      within(rowOf("Permissions", "Full Disk Access")).getByText("Allowed"),
    ).toBeInTheDocument();
    expect(within(rowOf("Permissions", "Calls in your browser")).queryByText("Allowed")).toBeNull();
  });

  it("an allowed one says Allowed, and Change opens its page in System Settings", async () => {
    const computer = new FakeComputer();
    computer.allowAll();
    const { user } = await openPermissions(computer);
    const mic = rowOf("Permissions", "Microphone");

    expect(within(mic).getByText("Allowed")).toBeInTheDocument();
    await user.click(
      within(mic).getByRole("button", { name: "Change Microphone in System Settings" }),
    );

    expect(computer.opened).toEqual(["mic"]);
  });

  it("one not allowed yet is asked from its row, and turns to Allowed", async () => {
    const computer = new FakeComputer();
    computer.allowAll();
    computer.states.meeting_audio = "prompt";
    const { user } = await openPermissions(computer);
    const meetingAudio = rowOf("Permissions", "Meeting audio");

    await user.click(within(meetingAudio).getByRole("button", { name: "Allow: Meeting audio" }));

    expect(computer.asked).toEqual(["meeting_audio"]);
    expect(await within(meetingAudio).findByText("Allowed")).toBeInTheDocument();
  });

  it("one refused before opens System Settings, since macOS never asks twice", async () => {
    const computer = new FakeComputer();
    computer.allowAll();
    computer.states.mic = "denied";
    const { user } = await openPermissions(computer);

    await user.click(
      within(rowOf("Permissions", "Microphone")).getByRole("button", {
        name: "Turn on: Microphone",
      }),
    );

    expect(computer.opened).toEqual(["mic"]);
    expect(computer.asked).toEqual([]);
  });

  it("Allow on an app switches it on, so macOS asks, and it turns to Allowed", async () => {
    const { user, computer } = await openPermissions();
    const notes = rowOf("Apps", "Notes");

    await user.click(within(notes).getByRole("button", { name: "Allow: Notes" }));

    await waitFor(() => expect(within(notes).getByText("Allowed")).toBeInTheDocument());
    expect(computer.macApps.find((app) => app.connector === "apple_notes")?.on).toBe(true);
    expect(
      within(screen.getByRole("list", { name: "Apps" }))
        .getAllByRole("listitem")
        .map((item) => item.querySelector("b")?.textContent),
    ).toEqual(["Contacts", "Notes", "Mail", "Messages"]);
  });

  it("an app switched on that macOS keeps out opens its System Settings page", async () => {
    const computer = new FakeComputer();
    computer.macRefuses.add("imessage");
    const { user } = await openPermissions(computer);
    const messages = rowOf("Apps", "Messages");
    await user.click(within(messages).getByRole("button", { name: "Allow: Messages" }));

    await user.click(await within(messages).findByRole("button", { name: "Turn on: Messages" }));

    expect(computer.macSettingsOpened).toEqual(["imessage"]);
  });

  it("leaves Open Atlas at login to Voice and keys › Startup, its one place", async () => {
    const { user } = await openPermissions();
    await screen.findByRole("region", { name: "Apps" });
    expect(screen.queryByRole("switch", { name: "Open Atlas at login" })).toBeNull();
    expect(screen.queryByRole("region", { name: "Other" })).toBeNull();
    await settingsTo(user, "Voice and keys");
    const startup = await screen.findByRole("region", { name: "Startup" });
    expect(within(startup).getByRole("switch", { name: "Open Atlas at login" })).toHaveAttribute(
      "aria-checked",
      "true",
    );
  });

  it("isn't a section on Windows", async () => {
    const computer = new FakeComputer();
    const page = await openMainWindow({ computer, platform: "win32" });
    await settingsTo(page.user, "Account");
    expect(
      within(screen.getByRole("navigation", { name: "Settings" })).queryByRole("button", {
        name: "This Mac",
      }),
    ).toBeNull();
  });
});
