// R191 on a view's card (2d3a49ead): a view that failed to open keeps its Try again waiting while
// the top bar says Atlas can't be reached, as every main key does.
import { act, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { McpAppCard, McpAppPage } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { signIn } from "./open-main-window";
import { engineDoes, openSessionPage } from "./open-session";

const PAGE: McpAppPage = {
  id: "page-1",
  html: "<!doctype html><p>demo</p>",
  connect_domains: [],
  resource_domains: [],
};

afterEach(() => {
  signIn.verdict = "signed-in";
  vi.useRealTimers();
});

it("a view that failed to open waits to try again while Atlas is out of reach", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = new FakeEngine();
  const opened = await openSessionPage(engine);
  // The page cannot be served: the card says so, with Try again.
  window.atlas.pages.serveApp = async () => {
    throw new Error("The view's page could not be served.");
  };
  await opened.user.type(opened.messageBox(), "Show me the CRM{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    const card: McpAppCard = {
      id: "app-1",
      session_id: run.sessionId,
      tool_call_id: "call-1",
      server: "Company CRM",
      tool: "find_contact_tool",
      page_id: PAGE.id,
      tool_input: {},
      tool_result: {},
    };
    engine.mcpApps.push(card);
    engine.mcpAppPages.push(PAGE);
    engine.publish(run.sessionId, "mcp_app.card", { card, page: PAGE });
    run.complete("Here it is.");
  });
  const view = await screen.findByRole("group", { name: "Company CRM's view" });
  const retry = await within(view).findByRole("button", { name: "Try again" });
  expect(retry).toBeEnabled();

  signIn.verdict = "unreachable";
  engine.refusing = true;
  await act(async () => engine.drop());
  await act(() => vi.advanceTimersByTimeAsync(2_000));

  expect(within(view).getByRole("button", { name: "Try again" })).toBeDisabled();
});
