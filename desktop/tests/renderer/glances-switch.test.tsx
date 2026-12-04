// Settings › Privacy › On this Mac: the Glances switch, on unless the user turns it off, with one
// line on what it reads and what it never reads, and a word when it waits for Accessibility. The
// permissions themselves are Settings › This Mac's. A PC has it as On this PC, off until the user
// switches it on; a computer with no Glances shows none.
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
      name: "Privacy",
    }),
  );
  return { ...page, computer };
}

/** The Glances row, found once On this Mac has drawn. */
async function glancesRow(): Promise<HTMLElement> {
  const here = await screen.findByRole("list", { name: "On this Mac" });
  const row = within(here)
    .getAllByRole("listitem")
    .find((item) => item.querySelector("b")?.textContent === "Glances");
  if (!row) throw new Error("No Glances row");
  return row;
}

describe("Settings › Privacy › On this Mac", () => {
  it("shows Glances alone, on, saying what it reads and never reads", async () => {
    await openPrivacy({ glances: true });

    const here = await screen.findByRole("list", { name: "On this Mac" });
    const rows = within(here).getAllByRole("listitem");
    expect(rows.map((row) => row.querySelector("b")?.textContent)).toEqual(["Glances"]);
    expect(within(here).getByRole("switch", { name: "Glances" })).toHaveAttribute(
      "aria-checked",
      "true",
    );
    expect(rows[0]).toHaveTextContent(/reads the words in the window you're using/i);
    expect(rows[0]).toHaveTextContent(/never a picture, a password, a private window/i);
    expect(within(here).queryByText("Accessibility")).toBeNull();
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
      /Glances is waiting for Accessibility/,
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

  it("on a PC, shows Glances off as On this PC, and switches it on", async () => {
    const { user, computer } = await openPrivacy({ glances: false, platform: "win32" });

    expect(screen.queryByRole("list", { name: "On this Mac" })).toBeNull();
    const here = await screen.findByRole("list", { name: "On this PC" });
    const glances = within(here).getByRole("switch", { name: "Glances" });
    expect(glances).toHaveAttribute("aria-checked", "false");
    expect(here).toHaveTextContent(/never a picture, a password, a private window/i);

    await user.click(glances);
    await waitFor(() => expect(glances).toHaveAttribute("aria-checked", "true"));
    expect(computer.glances).toBe(true);
  });

  it("isn't shown on a computer that has no Glances", async () => {
    await openPrivacy({ glances: null, platform: "win32" });

    await screen.findByRole("button", { name: "Export everything" });
    expect(screen.queryByRole("list", { name: "On this Mac" })).toBeNull();
    expect(screen.queryByRole("switch", { name: "Glances" })).toBeNull();
  });
});
