// Business categories combine native and hosted apps without changing their connection routes.
import { screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { McpPresetView } from "../../src/contract/generated";
import { connector, FakeConnectors } from "./fake-connectors";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo, pickKind } from "./open-main-window";

const preset = (
  over: Partial<McpPresetView> & Pick<McpPresetView, "id" | "name" | "category">,
): McpPresetView => ({
  service_id: over.id,
  url: `https://${over.id}.example/mcp`,
  auth: "oauth",
  business: "productivity",
  about: `${over.name} tools`,
  advertised_scopes: [],
  offered: false,
  problem: "Not switched on",
  checks_meeting_notes: false,
  ...over,
});

async function openCatalog(more: McpPresetView[] = []) {
  const native = new FakeConnectors([
    connector({ id: "hubspot", name: "HubSpot", shelf: "crm" }),
    connector({ id: "apollo", name: "Apollo", shelf: "find_people" }),
    connector({ id: "mailgun", name: "Mailgun", shelf: "outreach" }),
    connector({ id: "canva", name: "Canva", shelf: "docs" }),
    connector({ id: "zoho_desk", name: "Zoho Desk", shelf: "projects" }),
  ]);
  const engine = new FakeEngine();
  engine.handlers["mcp.catalog"] = (_, { answer }) =>
    answer({
      presets: [
        preset({
          id: "gong",
          name: "Gong",
          category: "sales",
          business: "sales",
          offered: true,
          problem: null,
        }),
        preset({ id: "daloopa", name: "Daloopa", category: "research", business: "finance" }),
        preset({ id: "buffer", name: "Buffer", category: "communications", business: "marketing" }),
        ...more,
      ],
    });
  const page = await openMainWindow({ engine, sources: native.sources });
  await railTo(page.user, /^Connectors/);
  return page;
}

it("combines CRM, prospecting and hosted sales apps under one Sales category", async () => {
  const { user } = await openCatalog();
  await pickKind(user, "Sales 3");
  const region = screen.getByRole("region", { name: "Add an app" });
  for (const name of ["HubSpot", "Apollo", "Gong"]) {
    expect(within(region).getByRole("article", { name })).toBeVisible();
  }
  expect(
    within(screen.getByRole("tablist", { name: "Sections" })).queryByRole("tab", {
      name: /^CRM|^Find people|^Outreach/,
    }),
  ).toBeNull();
  expect(screen.queryByRole("article", { name: "Buffer" })).toBeNull();
  await user.click(within(region).getByRole("button", { name: "Connect Gong" }));
  expect(await screen.findByRole("dialog", { name: "Connect Gong" })).toBeVisible();
});

it("counts only what can be connected; a search by category finds a hosted app that is switched off", async () => {
  const { user } = await openCatalog();
  // Daloopa, Finance's one app, is switched off, so Finance is no section key; Buffer, switched
  // off too, is not in Marketing's count (ESO-530).
  const keys = within(await screen.findByRole("tablist", { name: "Sections" }));
  expect(keys.queryByRole("tab", { name: /^Finance/ })).toBeNull();
  await pickKind(user, "Marketing 1");
  expect(screen.getByRole("article", { name: "Mailgun" })).toBeVisible();
  expect(screen.queryByRole("article", { name: "Buffer" })).toBeNull();

  const search = screen.getByRole("searchbox", { name: "Search connectors" });
  await user.type(search, "finance");
  const daloopa = screen.getByRole("article", { name: "Daloopa" });
  expect(within(daloopa).queryByText("Connection and permissions")).toBeNull();
  // An app this Atlas can't connect says why, in a grey line (ESO-429).
  expect(within(daloopa).getByText("Not switched on")).toBeVisible();
  expect(within(daloopa).queryByRole("button")).toBeNull();
  expect(screen.queryByRole("article", { name: "HubSpot" })).toBeNull();
  expect(screen.queryByRole("article", { name: "Mailgun" })).toBeNull();

  await user.clear(search);
  await user.type(search, "marketing");
  expect(screen.getByRole("article", { name: "Mailgun" })).toBeVisible();
  expect(screen.getByRole("article", { name: "Buffer" })).toBeVisible();
});

it("classifies design and customer-support apps by their purpose rather than old shelves", async () => {
  const { user } = await openCatalog();
  await pickKind(user, "Design and media 1");
  expect(screen.getByRole("article", { name: "Canva" })).toBeVisible();
  expect(screen.queryByRole("article", { name: "Zoho Desk" })).toBeNull();
  await pickKind(user, "Customer support 1");
  expect(screen.getByRole("article", { name: "Zoho Desk" })).toBeVisible();
  expect(screen.queryByRole("article", { name: "Canva" })).toBeNull();
});

it("files a hosted app under the business category the engine sends for it", async () => {
  const { user } = await openCatalog([
    preset({
      id: "ledgerly",
      name: "Ledgerly",
      category: "research",
      business: "finance",
      offered: true,
      problem: null,
    }),
  ]);
  await pickKind(user, "Finance 1");
  expect(screen.getByRole("article", { name: "Ledgerly" })).toBeVisible();
});
