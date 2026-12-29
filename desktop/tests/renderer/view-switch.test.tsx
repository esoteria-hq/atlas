// The switch and the unknowns.
import { act, cleanup, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { McpAppCard, McpAppPage } from "../../src/contract/generated";
import { $viewsOff, setViewsShown } from "../../src/renderer/store/views-off";
import { FakeEngine } from "./fake-engine";
import { engineDoes, openSessionPage } from "./open-session";

const PAGE: McpAppPage = {
  id: "p",
  html: "<p>demo</p>",
  connect_domains: [],
  resource_domains: [],
};

async function chatWith(cards: { server: string; page?: boolean }[]) {
  const engine = new FakeEngine();
  const opened = await openSessionPage(engine);
  await opened.user.type(opened.messageBox(), "Show both{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    cards.forEach(({ server, page = true }, n) => {
      const card: McpAppCard = {
        id: `app-${n}`,
        session_id: run.sessionId,
        tool_call_id: `call-${n}`,
        server,
        tool: "list",
        page_id: page ? PAGE.id : "missing",
        tool_input: {},
        tool_result: {},
      };
      engine.mcpApps.push(card);
      if (page) engine.publish(run.sessionId, "mcp_app.card", { card, page: PAGE });
    });
    engine.mcpAppPages.push(PAGE);
    run.complete("Here.");
  });
  return opened;
}

afterEach(() => {
  act(() => $viewsOff.set([]));
  cleanup();
  document.querySelectorAll("[data-view-parking]").forEach((each) => each.remove());
});

it("draws nothing for a connection whose views are off, and the others as before", async () => {
  await chatWith([{ server: "Company CRM" }, { server: "Ticket Desk" }]);
  await screen.findByRole("group", { name: "Ticket Desk's view" });
  await screen.findByRole("group", { name: "Company CRM's view" });
  act(() => setViewsShown("Company CRM", false));
  await waitFor(() =>
    expect(screen.queryByRole("group", { name: "Company CRM's view" })).toBeNull(),
  );
  expect(screen.getByRole("group", { name: "Ticket Desk's view" })).toBeTruthy();
  await waitFor(() =>
    expect(document.querySelectorAll('iframe[data-view="app-0"]')).toHaveLength(0),
  );
  act(() => setViewsShown("Company CRM", true));
  await screen.findByRole("group", { name: "Company CRM's view" });
});

it("draws nothing for a card whose page is absent, and throws nothing", async () => {
  await chatWith([{ server: "Company CRM", page: false }]);
  await waitFor(() => expect(document.querySelector("article[data-role='atlas']")).not.toBeNull());
  expect(screen.queryByRole("group", { name: "Company CRM's view" })).toBeNull();
  expect(screen.queryByRole("alert")).toBeNull();
});

describe("what Atlas does not know", () => {});
