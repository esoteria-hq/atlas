// Full keeps the box (FIX-SPEC-R6 S30): with the pane expanded, the chat's heading and messages
// are hidden and the box stays; the Status line once while Atlas works; a waiting card's row over
// the box whose Show leaves Full; one light and one invitation with nothing waiting, none with a
// card waiting; Escape goes back to beside.
import { act, cleanup, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { McpAppCard, McpAppPage } from "../../src/contract/generated";
import { TEARDOWN_MS } from "../../src/renderer/app/views/view-keeper";
import { FakeEngine } from "./fake-engine";
import { PRICING_DRAFT } from "./fake-execution-reviews";
import { engineDoes, openSessionPage } from "./open-session";

const PAGE: McpAppPage = {
  id: "p",
  html: "<p>demo</p>",
  connect_domains: [],
  resource_domains: [],
};

async function fullOnAView({ waiting = false }: { waiting?: boolean } = {}) {
  const engine = new FakeEngine();
  const opened = await openSessionPage(engine);
  await opened.user.type(opened.messageBox(), "Show the board{Enter}");
  const run = await engine.nextRun();
  const card: McpAppCard = {
    id: "app-1",
    session_id: run.sessionId,
    tool_call_id: "call-1",
    server: "Company CRM",
    tool: "board",
    page_id: PAGE.id,
    tool_input: {},
    tool_result: {},
  };
  await engineDoes(() => {
    engine.mcpApps.push(card);
    engine.mcpAppPages.push(PAGE);
    engine.publish(run.sessionId, "mcp_app.card", { card, page: PAGE });
    if (waiting) {
      run.toolStart("call-9", "DraftExternalMessage", {});
      run.toolComplete("call-9", "DraftExternalMessage", true, "Proposed.");
      run.proposeCard("call-9", { ...structuredClone(PRICING_DRAFT), session_id: run.sessionId });
    }
    run.complete("Here it is.");
  });
  const group = await screen.findByRole("group", { name: "Company CRM's view" });
  act(() => group.focus());
  await opened.user.click(within(group).getByRole("button", { name: "Open beside the chat" }));
  const aside = await screen.findByRole("complementary", { name: "Company CRM's view" });
  await opened.user.click(within(aside).getByRole("button", { name: "Expand" }));
  return { engine, run, opened, aside };
}

/** The lights drawn on screen (a card in the hidden chat draws none). */
const lights = () =>
  [...document.querySelectorAll(".dotlight")].filter((each) => !each.closest("[hidden]"));

afterEach(async () => {
  cleanup();
  await new Promise((done) => setTimeout(done, TEARDOWN_MS + 50));
  document.querySelectorAll("[data-view-parking]").forEach((each) => each.remove());
});

it("keeps the box in Full and hides the chat's messages", async () => {
  const { aside } = await fullOnAView();
  expect(screen.getByRole("textbox", { name: "Message Atlas" })).toBeVisible();
  expect(document.querySelector("article[data-role='atlas']")).not.toBeVisible();
  expect(screen.getAllByRole("textbox", { name: "Message Atlas" })).toHaveLength(1);
  // Nothing waits: the pane holds the one light and the box the one invitation.
  expect(lights()).toHaveLength(1);
  expect(aside.classList.contains("dotlight")).toBe(true);
  expect(within(aside).getByRole("button", { name: "Show the chat" })).toBeTruthy();
  // S19 sweep (2026-11-13): the light's far dots reach 38 px past the pane, which in Full spans
  // the page; the page clips them sideways, so Full never scrolls sideways.
  expect(aside.parentElement?.className).toContain("overflow-x-clip");
});

it("goes back to beside on Escape, the chat and its messages there again", async () => {
  const { opened } = await fullOnAView();
  await opened.user.click(document.body);
  await opened.user.keyboard("{Escape}");
  await waitFor(() => expect(document.querySelector("article[data-role='atlas']")).toBeVisible());
  const aside = screen.getByRole("complementary", { name: "Company CRM's view" });
  expect(within(aside).getByRole("button", { name: "Expand" })).toBeTruthy();
  expect(aside.classList.contains("dotlight")).toBe(false);
});

it("says over the box that Atlas is stopped, holds no light, and Show leaves Full", async () => {
  const { aside, opened } = await fullOnAView({ waiting: true });
  const row = await screen.findByRole("group", { name: "Atlas is stopped on 1 thing." });
  expect(lights()).toHaveLength(0);
  expect(aside.classList.contains("dotlight")).toBe(false);
  await opened.user.click(within(row).getByRole("button", { name: "Show" }));
  await waitFor(() => expect(document.querySelector("article[data-role='atlas']")).toBeVisible());
  expect(screen.queryByRole("group", { name: "Atlas is stopped on 1 thing." })).toBeNull();
});
