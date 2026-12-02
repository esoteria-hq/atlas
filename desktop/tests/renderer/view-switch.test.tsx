// The switch and the unknowns (FIX-SPEC-R6 S35): a connection's views switched off draw nothing
// in any chat while other connections' still show; and whatever a view says that Atlas does not
// know is answered or ignored, never thrown or drawn as an error.
import { act, cleanup, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { McpAppCard, McpAppPage } from "../../src/contract/generated";
import { answer, listedModes } from "../../src/renderer/app/cards/mcp-app-host";
import { TEARDOWN_MS } from "../../src/renderer/app/views/view-keeper";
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
      // A card whose page is absent comes by the list alone, its page read as none.
      if (page) engine.publish(run.sessionId, "mcp_app.card", { card, page: PAGE });
    });
    engine.mcpAppPages.push(PAGE);
    run.complete("Here.");
  });
  return opened;
}

afterEach(async () => {
  act(() => $viewsOff.set([]));
  cleanup();
  await new Promise((done) => setTimeout(done, TEARDOWN_MS + 50));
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

describe("what Atlas does not know", () => {
  const host = {
    card: { tool_input: {}, tool_result: {} },
    clicked: true,
    version: "1",
    mode: "inline" as const,
    box: { width: 1, height: 1 },
    variables: {},
  };
  it("answers an unknown request -32601 and ignores an unknown notification", () => {
    expect(answer({ jsonrpc: "2.0", id: 1, method: "ui/open-window", params: {} }, host)).toEqual([
      { kind: "reject", id: 1, code: -32601, message: "Unsupported method: ui/open-window" },
    ]);
    expect(answer({ jsonrpc: "2.0", method: "ui/notifications/sparkles" }, host)).toEqual([]);
    expect(
      answer({ jsonrpc: "2.0", id: 2, method: "ui/update-model-context", params: {} }, host)[0],
    ).toMatchObject({
      code: -32601,
    });
  });

  it("ignores a display mode Atlas does not know in a view's list", () => {
    expect(
      listedModes({ appCapabilities: { availableDisplayModes: ["pip", "theatre", "inline"] } }),
    ).toEqual(["inline"]);
    expect(listedModes({ appCapabilities: { availableDisplayModes: "fullscreen" } })).toEqual([
      "inline",
    ]);
    expect(listedModes({})).toEqual(["inline"]);
  });

  it("starts a view whose card has no tool result", () => {
    const said = answer({ jsonrpc: "2.0", method: "ui/notifications/initialized" }, host);
    expect(said.map((each) => each.kind)).toEqual(["initialized", "notify", "notify"]);
  });
});
