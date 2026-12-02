// Routing the cloud computer's browsing through this Mac is a tile among this Mac's apps on the
// Connectors page: off until the user switches it on in its drawer, which says plainly what they
// lend (their address, for every sign-in, form and failed check; slower pages; their upload; their
// country, which sites may answer in another language, currency or price). Only a Mac has it.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { connector, FakeConnectors } from "./fake-connectors";
import { FakeComputer } from "./fake-grants";
import { openMainWindow, railTo } from "./open-main-window";

const NAME = "Browsing through this Mac";
const SWITCH = "Route the cloud computer's browsing through this Mac";

async function openConnectors(macRoute: boolean | null) {
  const computer = new FakeComputer();
  computer.macRoute = macRoute;
  computer.allowAll();
  const opened = await openMainWindow({ computer, platform: "darwin" });
  await railTo(opened.user, /^Connectors/);
  return { ...opened, computer };
}

describe("Connectors → browsing through this Mac", () => {
  it("is off until switched on, and its drawer says what the user lends", async () => {
    const { user, computer } = await openConnectors(false);

    await user.type(await screen.findByRole("searchbox", { name: "Search connectors" }), NAME);
    await user.click(await screen.findByRole("button", { name: `Connect ${NAME}` }));
    const drawer = await screen.findByRole("dialog", { name: NAME });
    const routing = within(drawer).getByRole("switch", { name: SWITCH });
    expect(routing).toHaveAttribute("aria-checked", "false");
    expect(drawer).toHaveTextContent("Sites will see this Mac's internet address");
    expect(drawer).toHaveTextContent("every sign-in, form and failed check");
    expect(drawer).toHaveTextContent("Pages load more slowly");
    expect(drawer).toHaveTextContent("every page Atlas loads uses this Mac's upload");
    expect(drawer).toHaveTextContent("sites see this Mac's country");
    expect(drawer).toHaveTextContent("language, currency or prices");

    await user.click(routing);

    await waitFor(() => expect(routing).toHaveAttribute("aria-checked", "true"));
    expect(computer.macRoute).toBe(true);
    await user.click(screen.getByRole("button", { name: "Close" }));
    expect(
      within(screen.getByRole("region", { name: "Connected" })).getByRole("article", {
        name: NAME,
      }),
    ).toBeInTheDocument();
  });

  it("switching it off stops routing through this Mac", async () => {
    const { user, computer } = await openConnectors(true);

    await user.click(screen.getByRole("button", { name: `Manage ${NAME}` }));
    const routing = within(screen.getByRole("dialog", { name: NAME })).getByRole("switch", {
      name: SWITCH,
    });
    await user.click(routing);

    await waitFor(() => expect(routing).toHaveAttribute("aria-checked", "false"));
    expect(computer.macRoute).toBe(false);
  });

  it("on, it isn't counted among the connectors that read, but is among what's connected", async () => {
    await openConnectors(true);

    expect(
      await within(await screen.findByRole("region", { name: "Connected" })).findByRole("heading", {
        name: "Connected 1",
      }),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        /^1 connected\. Nothing needs you\. (Start with your email|Add the apps you sell with)/,
      ),
    ).toBeVisible();
    expect(screen.queryByText(/Nothing is connected yet/)).toBeNull();
    expect(screen.queryByText(/is reading/)).toBeNull();
  });

  it("beside an app that reads, the line counts both as Connected does, without calling it reading", async () => {
    const computer = new FakeComputer();
    computer.macRoute = true;
    computer.allowAll();
    const google = connector({
      id: "google",
      name: "Google",
      shelf: "mail_and_calendar",
      status: "on",
    });
    const opened = await openMainWindow({
      computer,
      platform: "darwin",
      sources: new FakeConnectors([google]).sources,
    });
    await railTo(opened.user, /^Connectors/);

    expect(
      await within(await screen.findByRole("region", { name: "Connected" })).findByRole("heading", {
        name: "Connected 2",
      }),
    ).toBeInTheDocument();
    expect(screen.getByText("2 connected. Nothing needs you.")).toBeVisible();
  });

  it("isn't shown on a computer that isn't a Mac", async () => {
    await openConnectors(null);

    await screen.findByRole("region", { name: "Add an app" });
    expect(screen.queryByRole("article", { name: NAME })).toBeNull();
  });
});
