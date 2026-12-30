// P2-C3: Glances privacy controls in Settings › Privacy (Pause 1h, blocklist, Clear history).
import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { FakeComputer } from "./fake-grants";
import { FakeSettings } from "./fake-settings";
import { openMainWindow, railTo } from "./open-main-window";

it("pauses Glances for 1 hour, manages blocked apps/sites, and clears Glances history", async () => {
  const computer = new FakeComputer();
  computer.allowAll();
  computer.glances = true;
  const settings = new FakeSettings();
  const { user } = await openMainWindow({
    computer,
    platform: "darwin",
    sources: settings.sources,
  });

  await railTo(user, "Settings");
  await user.click(
    within(await screen.findByRole("navigation", { name: "Settings" })).getByRole("button", {
      name: "Privacy and vault",
    }),
  );

  await user.click(await screen.findByRole("button", { name: "Pause for 1 hour" }));
  expect(await screen.findByRole("button", { name: "Resume Glances" })).toBeInTheDocument();
  expect(computer.glancePrivacy.pausedUntil).not.toBeNull();

  await user.click(screen.getByRole("button", { name: "Resume Glances" }));
  expect(await screen.findByRole("button", { name: "Pause for 1 hour" })).toBeInTheDocument();
  expect(computer.glancePrivacy.pausedUntil).toBeNull();

  const input = screen.getByRole("textbox", { name: "Block app or site" });
  await user.type(input, "Signal");
  await user.click(screen.getByRole("button", { name: "Block" }));
  await waitFor(() => expect(computer.glancePrivacy.apps).toEqual(["signal"]));

  await user.type(input, "https://hr.internal.corp/payroll");
  await user.click(screen.getByRole("button", { name: "Block" }));
  await waitFor(() => expect(computer.glancePrivacy.hosts).toEqual(["hr.internal.corp"]));

  await user.click(screen.getByRole("button", { name: "Remove signal" }));
  await waitFor(() => expect(computer.glancePrivacy.apps).toEqual([]));

  await user.click(screen.getByRole("button", { name: "Clear Glances history" }));
  const dialog = await screen.findByRole("dialog", { name: "Clear Glances history?" });
  await user.click(within(dialog).getByRole("button", { name: "Clear Glances" }));
  await waitFor(() => expect(settings.calls).toContain("clear glances"));
});
