// GitHub repository authority is explicitly selected in the real Connectors screen, in the
// GitHub connection's Manage drawer.
import { screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";

it("selects only the GitHub repositories the rep checks", async () => {
  const engine = new FakeEngine();
  engine.connections.push({
    id: "github-1",
    provider: "github",
    address: "octocat",
    name: "Octocat",
    state: "connected",
    products: ["Repositories"],
    problem: null,
    workspace: null,
    crm_account: null,
    settings: {},
    notice: null,
    connected_by: null,
  });
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Connectors/);
  const connected = screen.getByRole("region", { name: "Connected" });
  await user.click(within(connected).getByRole("button", { name: "Manage GitHub" }));
  const region = await screen.findByRole("region", { name: "GitHub repositories" });
  await user.click(within(region).getByText("Repositories"));
  await user.click(await within(region).findByRole("checkbox", { name: "acme/private" }));
  await user.click(within(region).getByRole("button", { name: "Save repository access" }));
  expect(engine.calls).toContain("github.select");
});
