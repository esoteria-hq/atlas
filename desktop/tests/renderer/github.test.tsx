// GitHub repository authority is explicitly selected in the GitHub connection's Manage drawer.
import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";

it("flags GitHub with no repositories selected, opens Repositories directly, and clears once saved", async () => {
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
    selected_repositories: 0,
  });
  engine.handlers["github.select"] = ({ connection_id, repository_ids }, { answer }) => {
    engine.cloud.githubSelected = repository_ids;
    const conn = engine.connections.find((c) => c.id === connection_id);
    if (conn) conn.selected_repositories = repository_ids.length;
    answer({ accepted: true });
  };

  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Connectors/);
  const connected = screen.getByRole("region", { name: "Connected" });
  const card = within(connected).getByRole("article", { name: "GitHub, needs setup" });
  expect(within(card).getByText("No repositories selected")).toBeInTheDocument();
  expect(screen.getByRole("list", { name: "At a glance" })).toHaveTextContent("1 needs setup");

  await user.click(within(card).getByRole("button", { name: "Add repos for GitHub" }));
  const region = await screen.findByRole("region", { name: "GitHub repositories" });
  await user.click(await within(region).findByRole("checkbox", { name: "acme/private" }));
  await user.click(within(region).getByRole("button", { name: "Save repository access" }));
  expect(engine.calls).toContain("github.select");

  await user.click(screen.getByRole("button", { name: "Close" }));
  await waitFor(() => {
    const updated = within(connected).getByRole("article", { name: "GitHub" });
    expect(within(updated).getByText("octocat · 1 repo")).toBeInTheDocument();
    expect(within(updated).getByRole("button", { name: "Manage GitHub" })).toBeInTheDocument();
  });
  expect(screen.getByRole("list", { name: "At a glance" })).not.toHaveTextContent("needs setup");
});
