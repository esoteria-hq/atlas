// The mark each app wears on Add an app (ESO-179): its vendor's own logo whichever id the catalog
// gives it (an engine connector, a hosted app's service, an app on this Mac), an app on this Mac
// with no logo of its own the set's glyph for what it is, and the name's first letter only where
// no mark is in hand (ESO-429).
import { screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { McpPresetView } from "../../src/contract/generated";
import { connector, FakeConnectors } from "./fake-connectors";
import { FakeEngine } from "./fake-engine";
import { FakeComputer } from "./fake-grants";
import { openMainWindow, railTo } from "./open-main-window";

const preset = (
  over: Partial<McpPresetView> & Pick<McpPresetView, "id" | "service_id" | "name">,
): McpPresetView => ({
  url: `https://${over.id}.example/mcp`,
  auth: "oauth",
  category: "communications",
  business: "communication",
  about: `${over.name} tools`,
  advertised_scopes: [],
  offered: false,
  problem: "Not switched on",
  checks_meeting_notes: false,
  ...over,
});

async function openCatalog() {
  const native = new FakeConnectors([
    connector({ id: "whatsapp_business", name: "WhatsApp Business", shelf: "outreach" }),
    connector({ id: "twilio", name: "Twilio", shelf: "outreach" }),
    connector({ id: "resend", name: "Resend", shelf: "outreach" }),
    connector({ id: "agentmail", name: "AgentMail", shelf: "outreach" }),
  ]);
  const engine = new FakeEngine();
  engine.handlers["mcp.catalog"] = (_, { answer }) =>
    answer({
      presets: [
        preset({ id: "grafana-cloud-mcp", service_id: "grafana-cloud-mcp", name: "Grafana Cloud" }),
        preset({ id: "speko", service_id: "speko", name: "Speko" }),
      ],
    });
  const computer = new FakeComputer();
  computer.macApps = [
    { connector: "apple_mail", on: false, needsPermission: false },
    { connector: "imessage", on: false, needsPermission: false },
  ];
  computer.allowAll();
  const page = await openMainWindow({
    engine,
    computer,
    platform: "darwin",
    sources: native.sources,
  });
  await railTo(page.user, /^Connectors/);
  return page;
}

type User = Awaited<ReturnType<typeof openCatalog>>["user"];

/** What an app's tile wears, found by its name: a vendor's logo, a glyph of the set by its name,
 * or the plug. */
async function markOf(user: User, name: string): Promise<string> {
  const search = await screen.findByRole("searchbox", { name: "Search connectors" });
  await user.clear(search);
  await user.type(search, name);
  const tile = within(screen.getByRole("region", { name: "Add an app" })).getByRole("article", {
    name,
  });
  // The mark leads the tile; its Connect key wears an icon of its own.
  const mark = tile.firstElementChild;
  if (!mark) return "none";
  if (mark.hasAttribute("data-letter-mark")) return `letter ${mark.textContent ?? ""}`;
  const glyph = mark.querySelector("svg[data-icon]");
  if (glyph) return glyph.getAttribute("data-icon") ?? "";
  return mark.querySelector("svg path") ? "logo" : "none";
}

it("an app wears its vendor's logo whichever id the catalog gives it", async () => {
  const { user } = await openCatalog();
  // An engine connector under its own id, and one under a product's id (WhatsApp Business).
  expect(await markOf(user, "Twilio")).toBe("logo");
  expect(await markOf(user, "Resend")).toBe("logo");
  expect(await markOf(user, "WhatsApp Business")).toBe("logo");
  // A hosted app, under its service's id.
  expect(await markOf(user, "Grafana Cloud")).toBe("logo");
  // An app on this Mac: its own logo where there is one, else the glyph for what it is.
  expect(await markOf(user, "iMessage")).toBe("logo");
  expect(await markOf(user, "Mail")).toBe("mail");
  // No mark in hand: the name's first letter, never two letters guessed from the name.
  expect(await markOf(user, "AgentMail")).toBe("letter A");
  expect(await markOf(user, "Speko")).toBe("letter S");
});
