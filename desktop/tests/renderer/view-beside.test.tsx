// A view beside the chat (FIX-SPEC-R6 S29): where a view starts, how it asks for more room and
// back, the same frame moved (never a second one), a newer view of its kind taking its place,
// and a past view shown as it was.
import { act, cleanup, screen, waitFor, within } from "@testing-library/react";
import { TEARDOWN_MS } from "../../src/renderer/app/views/view-keeper";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { McpAppCard, McpAppPage } from "../../src/contract/generated";
import { createSidePane, viewItem } from "../../src/renderer/store/side-pane";
import { comeOut } from "../../src/renderer/app/views/use-chat-views";
import { FakeEngine } from "./fake-engine";
import { engineDoes, openSessionPage } from "./open-session";

const PAGE: McpAppPage = {
  id: "p",
  html: "<p>demo</p>",
  connect_domains: [],
  resource_domains: [],
};
const cardOf = (sessionId: string, n: number): McpAppCard => ({
  id: `app-${n}`,
  session_id: sessionId,
  tool_call_id: `call-${n}`,
  server: "Company CRM",
  tool: "board",
  page_id: PAGE.id,
  tool_input: {},
  tool_result: {},
});

describe("the pane's store", () => {
  it("takes a view, and lets a newer view of its kind take its place and its line", () => {
    const pane = createSidePane();
    const older = viewItem({ id: "a", server: "Company CRM" });
    pane.open("s", older);
    expect(pane.of(pane.$pane.get(), "s").showing).toEqual({
      kind: "view",
      id: "a",
      name: "Company CRM",
    });
    pane.replace("s", "a", viewItem({ id: "b", server: "Company CRM" }));
    const here = pane.of(pane.$pane.get(), "s");
    expect(here.showing?.id).toBe("b");
    expect(here.opened.map((each) => each.id)).toEqual(["b"]);
    expect(here.expanded).toBe(false);
  });
});

async function chatWithViews(count = 1) {
  const engine = new FakeEngine();
  const opened = await openSessionPage(engine);
  await opened.user.type(opened.messageBox(), "Show the board{Enter}");
  const run = await engine.nextRun();
  const publish = (n: number) =>
    engineDoes(() => {
      const card = cardOf(run.sessionId, n);
      engine.mcpApps.push(card);
      engine.publish(run.sessionId, "mcp_app.card", { card, page: PAGE });
    });
  engine.mcpAppPages.push(PAGE);
  for (let n = 1; n <= count; n += 1) await publish(n);
  await engineDoes(() => run.complete("Here it is."));
  await waitFor(() => expect(document.querySelector("iframe[data-view]")).not.toBeNull());
  const frameOf = (id: string) => {
    const frame = document.querySelector<HTMLIFrameElement>(`iframe[data-view="${id}"]`);
    if (!frame?.contentWindow) throw new Error(`no frame for ${id}`);
    return frame;
  };
  const talk = (id: string) => {
    const frame = frameOf(id);
    const posted: Record<string, unknown>[] = [];
    vi.spyOn(frame.contentWindow as Window, "postMessage").mockImplementation(
      (message: unknown) => {
        posted.push(message as Record<string, unknown>);
      },
    );
    const says = (data: object) =>
      act(() => {
        window.dispatchEvent(
          new MessageEvent("message", {
            data: { jsonrpc: "2.0", ...data },
            source: frame.contentWindow,
          }),
        );
      });
    const click = () =>
      act(() => {
        Object.defineProperty(navigator, "userActivation", {
          configurable: true,
          value: { isActive: true, hasBeenActive: true },
        });
        frame.focus();
      });
    return { frame, posted, says, click };
  };
  return { engine, run, opened, publish, talk, frameOf };
}

const start = async (
  says: (data: object) => Promise<void> | void,
  modes: string[],
  height: number,
) => {
  await says({
    id: 1,
    method: "ui/initialize",
    params: { appCapabilities: { availableDisplayModes: modes } },
  });
  await says({ method: "ui/notifications/initialized" });
  await says({ method: "ui/notifications/size-changed", params: { height } });
};

afterEach(async () => {
  Reflect.deleteProperty(navigator, "userActivation");
  // A chat's frames are let go after their teardown's answer (300 ms at most): none is left
  // to answer for the next test's.
  cleanup();
  await new Promise((done) => setTimeout(done, TEARDOWN_MS + 50));
  document.querySelectorAll("[data-view-parking]").forEach((each) => each.remove());
});

const preview = () => screen.queryByRole("complementary", { name: "Company CRM's view" });

it("starts a view that lists inline and fits as a card, and the pane stays shut", async () => {
  const { talk } = await chatWithViews();
  await start(talk("app-1").says, ["inline", "fullscreen"], 240);
  expect(preview()).toBeNull();
  expect(screen.getByRole("group", { name: "Company CRM's view" })).toBeTruthy();
});

it("starts a view that only goes full, or is taller than a card, beside the chat with its row raised", async () => {
  const { talk } = await chatWithViews();
  const { frame, says } = talk("app-1");
  await start(says, ["fullscreen"], 900);
  const aside = await screen.findByRole("complementary", { name: "Company CRM's view" });
  // The same frame, moved: never a second.
  expect(within(aside).getByTitle("Company CRM's view")).toBe(frame);
  expect(document.querySelectorAll("iframe[data-view]")).toHaveLength(1);
  const row = document.querySelector("[data-view-row]");
  expect(row?.getAttribute("aria-current")).toBe("true");
  // It never starts expanded: the chat is still there.
  expect(screen.getByRole("textbox", { name: "Message Atlas" })).toBeVisible();
});

it("moves beside on a clicked ask for more room, and answers with the mode alone", async () => {
  const { talk } = await chatWithViews();
  const { frame, says, posted, click } = talk("app-1");
  await start(says, ["inline", "fullscreen"], 200);
  // No click: nothing moves, and the answer is the mode it is in.
  await says({ id: 2, method: "ui/request-display-mode", params: { mode: "fullscreen" } });
  expect(posted.find((each) => each["id"] === 2)).toEqual({
    jsonrpc: "2.0",
    id: 2,
    result: { mode: "inline" },
  });
  expect(preview()).toBeNull();
  // A mode Atlas has not, or one the view did not list: unchanged.
  await click();
  await says({ id: 3, method: "ui/request-display-mode", params: { mode: "pip" } });
  expect(posted.find((each) => each["id"] === 3)?.["result"]).toEqual({ mode: "inline" });
  await says({ id: 4, method: "ui/request-display-mode", params: { mode: "fullscreen" } });
  expect(posted.find((each) => each["id"] === 4)?.["result"]).toEqual({ mode: "fullscreen" });
  const aside = await screen.findByRole("complementary", { name: "Company CRM's view" });
  expect(within(aside).getByTitle("Company CRM's view")).toBe(frame);
  // jsdom has no moveBefore, so the moved frame starts again (the reload path) and is told,
  // as it starts, that it is beside now. With moveBefore it hears host-context-changed instead.
  const again = talk("app-1");
  await again.says({
    id: 9,
    method: "ui/initialize",
    params: { appCapabilities: { availableDisplayModes: ["inline", "fullscreen"] } },
  });
  expect(again.posted.find((each) => each["id"] === 9)).toMatchObject({
    result: {
      hostContext: {
        displayMode: "fullscreen",
        containerDimensions: { height: expect.any(Number) },
      },
    },
  });
  // Back to its card, from beside, when it fits one.
  await again.click();
  await again.says({ id: 5, method: "ui/request-display-mode", params: { mode: "inline" } });
  expect(again.posted.find((each) => each["id"] === 5)?.["result"]).toEqual({ mode: "inline" });
  await waitFor(() => expect(preview()).toBeNull());
});

it("opens beside by the head's key, and goes back to its card when the pane closes", async () => {
  const { talk, opened } = await chatWithViews();
  const { frame, says } = talk("app-1");
  await start(says, ["inline"], 200);
  const card = screen.getByRole("group", { name: "Company CRM's view" });
  act(() => card.focus());
  await opened.user.click(within(card).getByRole("button", { name: "Open beside the chat" }));
  const aside = await screen.findByRole("complementary", { name: "Company CRM's view" });
  expect(within(aside).queryByRole("button", { name: /Download/ })).toBeNull();
  await opened.user.click(within(aside).getByRole("button", { name: "Close" }));
  await waitFor(() =>
    expect(screen.getByRole("group", { name: "Company CRM's view" })).toBeTruthy(),
  );
  expect(document.querySelector('iframe[data-view="app-1"]')).toBe(frame);
});

it("lets a newer view of the kind take the older one's place beside; the older is shown as it was", async () => {
  const { talk, opened, engine } = await chatWithViews();
  await start(talk("app-1").says, ["fullscreen"], 900);
  await screen.findByRole("complementary", { name: "Company CRM's view" });
  // A follow-up brings a newer view of the same kind.
  await opened.user.type(opened.messageBox(), "Only the open deals{Enter}");
  const next = await engine.nextRun();
  await engineDoes(() => {
    const card = cardOf(next.sessionId, 2);
    engine.mcpApps.push(card);
    engine.publish(next.sessionId, "mcp_app.card", { card, page: PAGE });
    next.complete("Here they are.");
  });
  await waitFor(() => expect(document.querySelector('[data-view="app-2"]')).not.toBeNull());
  // The newer one is beside now, its row raised; the older one is a past row.
  await waitFor(() =>
    expect(
      document.querySelector("[data-view-row][aria-current='true']")?.closest("article")
        ?.textContent,
    ).toContain("Here they are."),
  );
  // The older one, opened beside again by its row, is out of date, with the newest a press away.
  const rows = [...document.querySelectorAll<HTMLElement>("[data-view-row]")];
  const older = rows.find((row) => row.getAttribute("aria-current") !== "true");
  if (!older) throw new Error("no past row");
  await opened.user.click(older);
  const aside = await screen.findByRole("complementary", { name: "Company CRM's view" });
  expect(within(aside).getByText("This view is out of date.")).toBeTruthy();
  expect(within(aside).getByRole("button", { name: "Show the newest" })).toBeTruthy();
});

describe("touch and say (S31)", () => {
  it("asks what to change while a view is beside, and goes back when it closes", async () => {
    const { talk, opened } = await chatWithViews();
    await start(talk("app-1").says, ["fullscreen"], 900);
    const aside = await screen.findByRole("complementary", { name: "Company CRM's view" });
    expect(screen.getByRole("textbox", { name: "Message Atlas" })).toHaveAttribute(
      "placeholder",
      "Say what to change",
    );
    await opened.user.click(within(aside).getByRole("button", { name: "Close" }));
    await waitFor(() =>
      expect(screen.getByRole("textbox", { name: "Message Atlas" })).toHaveAttribute(
        "placeholder",
        "Follow up",
      ),
    );
  });

  it("goes in by Return on the card, and comes out on its surface", async () => {
    const { talk } = await chatWithViews();
    const { frame, says } = talk("app-1");
    await start(says, ["inline"], 200);
    const card = screen.getByRole("group", { name: "Company CRM's view" });
    expect(card).toHaveAttribute("tabindex", "0");
    act(() => card.focus());
    await act(async () => {
      card.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
    });
    expect(document.activeElement).toBe(frame);
    act(() => comeOut());
    expect(document.activeElement).toBe(card);
    expect(card.classList.contains("raise")).toBe(true);
  });

  it("lights the pane plum while Atlas works on the view, and never twice", async () => {
    const engine = new FakeEngine();
    const opened = await openSessionPage(engine);
    await opened.user.type(opened.messageBox(), "Show the board{Enter}");
    const run = await engine.nextRun();
    engine.mcpAppPages.push(PAGE);
    await engineDoes(() => {
      const card = cardOf(run.sessionId, 1);
      engine.mcpApps.push(card);
      engine.publish(run.sessionId, "mcp_app.card", { card, page: PAGE });
      run.status("Working on the board");
    });
    const frame = await waitFor(() => {
      const found = document.querySelector<HTMLIFrameElement>('iframe[data-view="app-1"]');
      if (!found?.contentWindow) throw new Error("no frame");
      return found;
    });
    const says = (data: object) =>
      act(() => {
        window.dispatchEvent(
          new MessageEvent("message", {
            data: { jsonrpc: "2.0", ...data },
            source: frame.contentWindow,
          }),
        );
      });
    await start(says, ["fullscreen"], 900);
    const aside = await screen.findByRole("complementary", { name: "Company CRM's view" });
    await waitFor(() => expect(aside.classList.contains("dotlight-working")).toBe(true));
    expect(
      [...document.querySelectorAll(".dotlight")].filter((each) => !each.closest("[hidden]")),
    ).toHaveLength(1);
    await engineDoes(() => run.complete("Done."));
    await waitFor(() => expect(aside.classList.contains("dotlight")).toBe(false));
  });
});
