// Computer control on a new Mac and a return to permissions on a configured Mac.
import { screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { FakeComputer } from "./fake-grants";
import { openMainWindow } from "./open-main-window";

async function welcome(apps = false, full = false) {
  const computer = new FakeComputer({ onboarded: false });
  computer.macApps = [
    { connector: "mac_apps", on: apps, needsPermission: false },
    { connector: "mac_screen_control", on: full, needsPermission: false },
    { connector: "mac_files", on: true, needsPermission: false },
  ];
  const mac = computer.bridge.mac;
  const turnOn = vi.spyOn(mac, "switchOn");
  const turnOff = vi.spyOn(mac, "switchOff");
  const { user } = await openMainWindow({ computer, platform: "darwin", bridge: { mac } });
  await screen.findByRole("group", { name: "Computer control" });
  return { user, computer, turnOn, turnOff };
}

const choice = (name: string) => screen.getByRole("radio", { name });
const save = () => screen.getByRole("button", { name: "Save and open Atlas" });

describe("Computer control in onboarding", () => {
  it("starts with answers only and needs a separate save before enabling both connectors", async () => {
    const { user, computer, turnOn } = await welcome();
    expect(choice("Answers only")).toBeChecked();
    await user.click(choice("Apps and full screen"));
    expect(screen.getByText(/approve each full-screen task/i)).toHaveTextContent("⌘⇧Esc");
    expect(turnOn).not.toHaveBeenCalled();
    await user.click(save());
    await waitFor(() => expect(computer.onboarded).toBe(true));
    expect(computer.macApps.filter((a) => a.on).map((a) => a.connector)).toEqual([
      "mac_apps",
      "mac_screen_control",
      "mac_files",
    ]);
  });

  it("leaves the user's existing settings intact on skip, even if only the screen switch is on", async () => {
    const { user, computer, turnOn, turnOff } = await welcome(false, true);
    expect(screen.getByText(/Full-screen control is on and Apps is off/)).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Skip for now" }));
    await waitFor(() => expect(computer.onboarded).toBe(true));
    expect(turnOn).not.toHaveBeenCalled();
    expect(turnOff).not.toHaveBeenCalled();
  });

  it("can opt into background work alone, without any foreground access", async () => {
    const { user, computer, turnOn } = await welcome();
    await user.click(choice("Apps"));
    await user.click(save());
    await waitFor(() => expect(computer.onboarded).toBe(true));
    expect(turnOn).toHaveBeenCalledTimes(1);
    expect(turnOn).toHaveBeenCalledWith("mac_apps");
    expect(computer.macApps.find((a) => a.connector === "mac_screen_control")?.on).toBe(false);
  });

  it("recognizes a saved full-screen choice and drops foreground control first on downgrade", async () => {
    const { user, computer, turnOff } = await welcome(true, true);
    expect(choice("Apps and full screen")).toBeChecked();
    await user.click(choice("Answers only"));
    await user.click(save());
    await waitFor(() => expect(computer.onboarded).toBe(true));
    expect(turnOff.mock.calls).toEqual([["mac_screen_control"], ["mac_apps"]]);
    expect(computer.macApps.filter((a) => a.on).map((a) => a.connector)).toEqual(["mac_files"]);
  });

  it("shows what was saved when the second switch fails and lets the user revoke the first", async () => {
    const { user, computer, turnOn } = await welcome();
    turnOn.mockImplementation(async (key) => {
      if (key === "mac_screen_control") throw new Error("No response");
      return computer.bridge.mac.switchOn(key);
    });
    await user.click(choice("Apps and full screen"));
    await user.click(save());
    expect(await screen.findByText(/couldn't save the whole choice/)).toBeVisible();
    expect(choice("Apps")).toBeChecked();
    expect(computer.onboarded).toBe(false);
    await user.click(choice("Answers only"));
    await user.click(save());
    await waitFor(() => expect(computer.onboarded).toBe(true));
    expect(computer.macApps.filter((a) => a.on).map((a) => a.connector)).toEqual(["mac_files"]);
  });

  it("distinguishes the saved choice from missing macOS permissions", async () => {
    const { user, computer } = await welcome();
    computer.macRefuses.add("mac_apps");
    await user.click(choice("Apps"));
    expect(screen.getByText(/Approve each app/)).toBeVisible();
    expect(screen.getByText(/App control needs Accessibility and Screen Recording/)).toBeVisible();
    await user.click(save());
    await waitFor(() => expect(computer.onboarded).toBe(true));
    expect(computer.macApps.find((a) => a.connector === "mac_apps")).toMatchObject({
      on: true,
      needsPermission: true,
    });
  });
});
