// Waiting in a chat: a wait on a busy provider is Atlas's own and shows nothing, like its steps;
// a wait on the user's permission on a Mac is Grok Bot's card, which goes once the wait is over
// (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
import { cleanup, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { MacPermissionWait, ProviderWait } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { FakeComputer } from "./fake-grants";
import { openMainWindow } from "./open-main-window";
import { engineDoes, messageBox, openSessionPage, sessionLog } from "./open-session";

describe("waiting on a busy provider", () => {
  it("shows nothing in the chat: the orb keeps moving until Atlas says something", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Read on in #busy{Enter}");
    const run = await engine.nextRun();

    await engineDoes(() =>
      run.toolWaiting("call-1", {
        provider: "Slack",
        reason: "it limits how often Atlas may read",
        seconds: 60,
      }),
    );

    const log = within(sessionLog());
    expect(log.queryByText(/Waiting on Slack/)).not.toBeInTheDocument();
    expect(log.getByRole("status", { name: "Atlas is working" })).toBeInTheDocument();
    await engineDoes(() => run.toolWaiting("call-1", null));
    await engineDoes(() => run.send("Read the next 15 messages in #busy."));
    await engineDoes(() => run.complete());
    expect(log.getByText("Read the next 15 messages in #busy.")).toBeInTheDocument();
  });
});

describe("waiting for permission on a Mac (Grok Bot's card)", () => {
  const FULL_DISK_ACCESS: MacPermissionWait = {
    device_id: "this-mac",
    device_name: "Work MacBook",
    connector: "imessage",
    permission: "full_disk_access",
  };
  const ON_THIS_MAC: ProviderWait = {
    provider: "Work MacBook",
    reason: "it needs Full Disk Access for Atlas",
    seconds: 600,
    permission: FULL_DISK_ACCESS,
  };

  async function waiting(wait: ProviderWait) {
    const engine = new FakeEngine();
    const computer = new FakeComputer();
    const { user } = await openMainWindow({ engine, computer });
    await user.type(messageBox(), "What did Priya text me?{Enter}");
    const run = await engine.nextRun();
    // A chat's run sends no steps: the wait alone says what it waits on.
    await engineDoes(() => run.toolWaiting("call-1", wait));
    return { user, run, computer };
  }

  it("says so on a card whose Open settings and Reopen Atlas work here", async () => {
    const { user, run, computer } = await waiting(ON_THIS_MAC);

    const card = within(
      screen.getByRole("region", { name: "Waiting for permission on Work MacBook" }),
    );
    expect(card.getByText(/Full Disk Access/)).toBeVisible();
    await user.click(card.getByRole("button", { name: "Open settings" }));
    await user.click(card.getByRole("button", { name: "Reopen Atlas" }));
    expect(computer.macSettingsOpened).toEqual(["imessage"]);
    expect(computer.reopened).toBe(1);

    await engineDoes(() => run.toolWaiting("call-1", null));
    expect(screen.queryByRole("region", { name: /Waiting for permission/ })).toBeNull();
  });

  it("names what Mail and Contacts need, with no reopen", async () => {
    for (const [wait, needed] of [
      [
        { ...FULL_DISK_ACCESS, connector: "apple_mail", permission: "automation" },
        "Automation for Mail",
      ],
      [
        { ...FULL_DISK_ACCESS, connector: "mac_contacts", permission: "contacts" },
        "Contacts access",
      ],
    ] as const) {
      await waiting({ ...ON_THIS_MAC, permission: wait });
      const card = within(
        screen.getByRole("region", { name: "Waiting for permission on Work MacBook" }),
      );
      expect(card.getByText(new RegExp(needed))).toBeVisible();
      expect(card.queryByRole("button", { name: "Reopen Atlas" })).toBeNull();
      cleanup();
    }
  });

  // macOS has its own prompt for each folder and shows it only when Atlas asks, so the card asks
  // (docs/adr/2026-11-13-onboarding-asks-for-folders-and-requires-four.md).
  it("Files' folders are asked for from the card: Allow, no System Settings and no reopen", async () => {
    const { user } = await waiting({
      ...ON_THIS_MAC,
      permission: { ...FULL_DISK_ACCESS, connector: "mac_files", permission: "files_and_folders" },
    });
    const switchedOn = vi.spyOn(window.atlas.mac, "switchOn");

    const card = within(
      screen.getByRole("region", { name: "Waiting for permission on Work MacBook" }),
    );
    expect(card.getByText(/Allow each folder when your Mac asks/)).toBeVisible();
    expect(card.queryByText(/Full Disk Access/)).toBeNull();
    expect(card.queryByRole("button", { name: "Open settings" })).toBeNull();
    expect(card.queryByRole("button", { name: "Reopen Atlas" })).toBeNull();
    await user.click(card.getByRole("button", { name: "Allow" }));

    expect(switchedOn).toHaveBeenCalledWith("mac_files");
  });

  it("names the other Mac and opens nothing here when the permission is wanted there", async () => {
    await waiting({
      ...ON_THIS_MAC,
      permission: { ...FULL_DISK_ACCESS, device_id: "home-imac", device_name: "Home iMac" },
    });

    const card = within(
      screen.getByRole("region", { name: "Waiting for permission on Home iMac" }),
    );
    expect(card.getByText(/Atlas needs Full Disk Access on Home iMac/)).toBeVisible();
    expect(card.queryByRole("button", { name: "Open settings" })).toBeNull();
  });
});
