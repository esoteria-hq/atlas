// Settings › Privacy › On this Mac: the Glances switch.
import { act, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeComputer } from "./fake-grants";
import { FakeSettings } from "./fake-settings";
import { openMainWindow, railTo } from "./open-main-window";

async function openPrivacy({
  glances,
  accessibility = "granted",
  platform = "darwin",
}: {
  glances: boolean | null;
  accessibility?: "granted" | "prompt";
  platform?: "darwin" | "win32";
}) {
  const computer = new FakeComputer();
  computer.allowAll();
  computer.states = { ...computer.states, accessibility };
  computer.glances = glances;
  const page = await openMainWindow({
    computer,
    platform,
    sources: new FakeSettings().sources,
  });
  await railTo(page.user, "Settings");
  await page.user.click(
    within(await screen.findByRole("navigation", { name: "Settings" })).getByRole("button", {
      name: "Privacy and vault",
    }),
  );
  return { ...page, computer };
}

async function glancesRow(): Promise<HTMLElement> {
  const here = await screen.findByRole("list", { name: "Glances" });
  const row = within(here)
    .getAllByRole("listitem")
    .find((item) => item.querySelector("b")?.textContent?.startsWith("Glances on "));
  if (!row) throw new Error("No Glances row");
  return row;
}

describe("Settings › Privacy › Glances", () => {
  it("shows Glances on this Mac with Active state when Accessibility is granted", async () => {
    await openPrivacy({ glances: true });

    const row = await glancesRow();
    expect(row).toHaveTextContent("Glances on this Mac");
    expect(row).toHaveTextContent("Active");
    expect(within(row).getByRole("switch", { name: "Glances" })).toHaveAttribute(
      "aria-checked",
      "true",
    );
    expect(within(row).queryByText("Accessibility")).toBeNull();
  });

  it("switches Glances off and on again for this Mac", async () => {
    const { user, computer } = await openPrivacy({ glances: true });
    const glances = await screen.findByRole("switch", { name: "Glances" });

    await user.click(glances);
    await waitFor(() => expect(glances).toHaveAttribute("aria-checked", "false"));
    expect(computer.glances).toBe(false);

    await user.click(glances);
    await waitFor(() => expect(glances).toHaveAttribute("aria-checked", "true"));
    expect(computer.glances).toBe(true);
  });

  it("says Glances is waiting for Accessibility, with the way to grant it", async () => {
    const { user, computer } = await openPrivacy({ glances: true, accessibility: "prompt" });
    const row = await glancesRow();

    expect(await within(row).findByRole("status")).toHaveTextContent(
      /Waiting for Accessibility in System Settings/,
    );
    await user.click(
      within(row).getByRole("button", { name: "Open System Settings for Accessibility" }),
    );
    expect(computer.opened).toEqual(["accessibility"]);
  });

  it("says nothing is waiting while Glances is off", async () => {
    await openPrivacy({ glances: false, accessibility: "prompt" });
    expect(within(await glancesRow()).queryByRole("status")).toBeNull();
  });

  it("drops the notice once Accessibility is allowed", async () => {
    const { computer } = await openPrivacy({ glances: true, accessibility: "prompt" });
    const row = await glancesRow();
    await within(row).findByRole("status");

    computer.states = { ...computer.states, accessibility: "granted" };
    await act(async () => window.dispatchEvent(new Event("focus")));

    await waitFor(() => expect(within(row).queryByRole("status")).toBeNull());
  });

  it("on a PC, shows Glances off as this PC, and switches it on", async () => {
    const { user, computer } = await openPrivacy({ glances: false, platform: "win32" });

    const row = await glancesRow();
    expect(row).toHaveTextContent("Glances on this PC");
    const glances = within(row).getByRole("switch", { name: "Glances" });
    expect(glances).toHaveAttribute("aria-checked", "false");

    await user.click(glances);
    await waitFor(() => expect(glances).toHaveAttribute("aria-checked", "true"));
    expect(computer.glances).toBe(true);
  });

  it("isn't shown on a computer that has no Glances", async () => {
    await openPrivacy({ glances: null, platform: "win32" });

    await screen.findByRole("button", { name: "Export everything" });
    expect(screen.queryByRole("list", { name: "Glances" })).toBeNull();
    expect(screen.queryByRole("switch", { name: "Glances" })).toBeNull();
  });
});
