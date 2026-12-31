// The mark each app wears on Add an app: its vendor's logo, else the set's glyph, else its first
// letter.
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
    connector({ id: "intercom", name: "Intercom", shelf: "crm" }),
    connector({ id: "unknown_custom", name: "UnknownApp", shelf: "outreach" }),
  ]);
  const engine = new FakeEngine();
  engine.handlers["mcp.catalog"] = (_, { answer }) =>
    answer({
      presets: [
        preset({ id: "grafana-cloud-mcp", service_id: "grafana-cloud-mcp", name: "Grafana Cloud" }),
        preset({ id: "airops", service_id: "airops", name: "AirOps" }),
        preset({ id: "speko", service_id: "speko", name: "Speko" }),
      ],
    });
  engine.handlers["mcp.list"] = (_, { answer }) =>
    answer({
      connections: [
        {
          id: "conn-airops-uuid",
          name: "AirOps",
          url: "https://mcp.airops.com/mcp",
          auth: "oauth",
          state: "connected",
          problem: null,
          generation: 1,
          revision: 1,
          checked_at: 0,
          tools: [],
          preset_id: "airops",
        },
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

async function markOf(user: User, name: string): Promise<string> {
  const search = await screen.findByRole("searchbox", { name: "Search connectors" });
  await user.clear(search);
  await user.type(search, name);
  const tile = within(screen.getByRole("region", { name: "Add an app" })).getByRole("article", {
    name,
  });
  const mark = tile.querySelector(".plate");
  if (!mark) return "none";
  if (mark.hasAttribute("data-letter-mark")) return `letter ${mark.textContent ?? ""}`;
  const glyph = mark.querySelector("svg[data-icon]");
  if (glyph) return glyph.getAttribute("data-icon") ?? "";
  if (mark.querySelector("img[data-brand-icon]")) return "brand-icon";
  return mark.querySelector("svg path") ? "logo" : "none";
}

it("an app wears its vendor's logo whichever id the catalog gives it", async () => {
  const { user } = await openCatalog();
  expect(await markOf(user, "Twilio")).toBe("logo");
  expect(await markOf(user, "Resend")).toBe("logo");
  expect(await markOf(user, "WhatsApp Business")).toBe("logo");
  expect(await markOf(user, "Intercom")).toBe("logo");
  expect(await markOf(user, "Grafana Cloud")).toBe("logo");
  expect(await markOf(user, "iMessage")).toBe("logo");
  expect(await markOf(user, "Mail")).toBe("mail");
  expect(await markOf(user, "AgentMail")).toBe("brand-icon");
  expect(await markOf(user, "Speko")).toBe("brand-icon");
  expect(await markOf(user, "UnknownApp")).toBe("letter U");

  await user.clear(screen.getByRole("searchbox", { name: "Search connectors" }));
  const connectedCard = within(screen.getByRole("region", { name: /^Connected/ })).getByRole(
    "article",
    { name: "AirOps" },
  );
  expect(connectedCard.querySelector("img[data-brand-icon]")).not.toBeNull();
});
