// Option 1 direct-chat right pane (single header toggle, segmented pane tabs, chat files list)
// and right-aligned Model·Effort picker next to Usage on Home and Session composers.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { NOTES, PROPOSAL } from "./file-cards-world";
import { openMainWindow } from "./open-main-window";
import { engineDoes, openFromRail, openSessionPage, openTeammateSession } from "./open-session";

function enableUsageRing(engine: FakeEngine) {
  engine.modelKey.view = {
    ...engine.modelKey.view,
    use: "own-key",
    provider: "anthropic",
    model: "claude-sonnet-5-5",
    saved_at: 1_791_550_000,
  };
  engine.handlers["cost.read"] = (_params, { answer }) =>
    answer({
      model_billed_usd: 0.05,
      paid_tools_estimated_usd: 0,
      computer_estimated_usd: 0,
      reserved_or_uncertain_usd: 0,
      infrastructure_uncertain: false,
      pricing_configured: true,
      storage_month_estimated_usd: null,
      server_month_estimated_usd: null,
      input_tokens: 1_000,
      cached_tokens: 0,
      output_tokens: 400,
      reasoning_tokens: 0,
    });
}

function assertRightClusterOrder(toolbar: HTMLElement, sendName: "Start" | "Send") {
  const attach = within(toolbar).getByRole("button", { name: "Attach a file" });
  const modelPicker = within(toolbar).getByRole("button", { name: "Choose model" });
  const usage = within(toolbar).getByRole("button", { name: "Usage" });
  const mic = within(toolbar).getByRole("button", { name: "Talk" });
  const send = within(toolbar).getByRole("button", { name: sendName });

  const rightCluster = modelPicker.closest("div.ml-auto");
  expect(rightCluster).not.toBeNull();
  expect(rightCluster).not.toContainElement(attach);
  expect(rightCluster).toContainElement(usage);
  expect(rightCluster).toContainElement(mic);
  expect(rightCluster).toContainElement(send);

  expect(
    modelPicker.compareDocumentPosition(usage) & Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
  expect(usage.compareDocumentPosition(mic) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(mic.compareDocumentPosition(send) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
}

describe("direct chat composer model picker placement", () => {
  it("places Model·Effort picker in the right cluster before Usage, Mic, and Send and opens right-aligned on Home and Session", async () => {
    const engine = new FakeEngine();
    enableUsageRing(engine);
    const { user } = await openMainWindow({ engine });

    const homeToolbar = await waitFor(() => {
      const node = document.querySelector<HTMLElement>("[data-composer-toolbar]");
      if (!node) throw new Error("expected Home composer toolbar");
      within(node).getByRole("button", { name: "Usage" });
      return node;
    });
    assertRightClusterOrder(homeToolbar, "Start");

    await user.click(within(homeToolbar).getByRole("button", { name: "Choose model" }));
    const homeDialog = await screen.findByRole("dialog", { name: "Model and reasoning effort" });
    expect(homeDialog.className).toContain("right-0");
    expect(homeDialog.className).not.toContain("left-0");
    await user.keyboard("{Escape}");

    await user.click(screen.getByRole("button", { name: "Start a new chat" }));
    const sessionToolbar = await waitFor(() => {
      const box = screen.getByRole("textbox", { name: "Message Atlas" });
      const node = box.closest("form")?.querySelector<HTMLElement>("[data-composer-toolbar]");
      if (!node) throw new Error("expected Session composer toolbar");
      within(node).getByRole("button", { name: "Usage" });
      return node;
    });
    assertRightClusterOrder(sessionToolbar, "Send");

    await user.click(within(sessionToolbar).getByRole("button", { name: "Choose model" }));
    const sessionDialog = await screen.findByRole("dialog", { name: "Model and reasoning effort" });
    expect(sessionDialog.className).toContain("right-0");
    expect(sessionDialog.className).not.toContain("left-0");
  });
});

describe("direct chat Option 1 right pane", () => {
  it("shows one quiet panel toggle in the center header without duplicated Files/Browser tabs", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Summarize Q3 notes{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => run.complete("Done."));

    const toggle = screen.getByRole("button", { name: "Toggle chat panel" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("button", { name: "Cloud computer" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Atlas's browser" })).toBeNull();
    expect(screen.queryByRole("tablist", { name: "Chat panel" })).toBeNull();
    expect(screen.queryByRole("tab", { name: /^Files/ })).toBeNull();
    expect(screen.queryByRole("tab", { name: /^Browser/ })).toBeNull();
  });

  it("opens Files empty state, switches to Browser, and closes on toggle or Close", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Hello Atlas{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => run.complete("Hi there."));

    const toggle = screen.getByRole("button", { name: "Toggle chat panel" });
    await user.click(toggle);

    expect(toggle).toHaveAttribute("aria-expanded", "true");
    const pane = await screen.findByRole("complementary", { name: "Files" });
    const tablist = within(pane).getByRole("tablist", { name: "Chat panel" });
    expect(within(tablist).getByRole("tab", { name: "Files" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(within(tablist).getByRole("tab", { name: "Browser" })).toHaveAttribute(
      "aria-selected",
      "false",
    );
    expect(
      await within(pane).findByText("Files and documents created in this chat appear here."),
    ).toBeVisible();
    expect(screen.getAllByRole("tablist", { name: "Chat panel" })).toHaveLength(1);

    await user.click(within(tablist).getByRole("tab", { name: "Browser" }));
    const browserPane = await screen.findByRole("complementary", { name: "Cloud computer" });
    expect(within(browserPane).getByRole("tab", { name: "Browser" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(within(browserPane).getByRole("tab", { name: "Files" })).toHaveAttribute(
      "aria-selected",
      "false",
    );

    await user.click(toggle);
    expect(screen.queryByRole("complementary")).toBeNull();
    expect(toggle).toHaveAttribute("aria-expanded", "false");

    await user.click(toggle);
    const reopened = await screen.findByRole("complementary", { name: "Cloud computer" });
    await user.click(within(reopened).getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("complementary")).toBeNull();
  });

  it("lists session files, previews a file with a back-to-all-files bar, and shows file count on toggle", async () => {
    const engine = new FakeEngine();
    engine.stored.createdWith("direct-files", { chat_mode: "direct" });
    engine.publishedFiles.set(PROPOSAL.id, { ...PROPOSAL, session_id: "direct-files" });
    engine.publishedBytes.set(PROPOSAL.id, new TextEncoder().encode("bytes of proposal"));
    engine.publishedFiles.set(NOTES.id, { ...NOTES, session_id: "direct-files" });
    engine.publishedBytes.set(NOTES.id, new TextEncoder().encode("bytes of notes.md"));
    engine.seed(
      "direct-files",
      [
        ["rep", "Create the proposal and notes"],
        ["atlas", "Both files are ready."],
      ],
      "Direct files",
    );

    const { user } = await openMainWindow({ engine });
    await openFromRail("Direct files");

    const toggle = await screen.findByRole("button", { name: "Toggle chat panel" });
    await waitFor(() => expect(toggle).toHaveTextContent("2"));

    await user.click(toggle);
    const pane = await screen.findByRole("complementary", { name: "Files" });
    const filesTab = within(pane).getByRole("tab", { name: /Files/ });
    expect(filesTab).toHaveAttribute("aria-selected", "true");
    expect(filesTab).toHaveTextContent("2");

    const fileList = await within(pane).findByRole("list", { name: "Chat files" });
    expect(within(fileList).getByRole("button", { name: /Acme proposal\.pdf/ })).toBeVisible();
    const notesRow = within(fileList).getByRole("button", { name: /notes\.md/ });
    expect(notesRow).toBeVisible();

    await user.click(notesRow);
    const previewPane = await screen.findByRole("complementary", { name: "Preview" });
    expect(within(previewPane).getByRole("tab", { name: /Files/ })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(await within(previewPane).findByText("bytes of notes.md")).toBeVisible();

    const backButton = within(previewPane).getByRole("button", { name: "All files" });
    await user.click(backButton);
    expect(await screen.findByRole("complementary", { name: "Files" })).toBeVisible();
    expect(await screen.findByRole("list", { name: "Chat files" })).toBeVisible();
  });

  it("opens directly to Browser when browsingNow is active and shows the live indicator", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Check Acme pricing online{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => {
      run.toolStart("nav", "OpenUrl", { url: "https://acme.com/pricing" });
      run.status("is on its cloud computer", true);
    });

    const toggle = screen.getByRole("button", { name: "Toggle chat panel" });
    expect(toggle.querySelector("[data-browser-dot='browsing']")).not.toBeNull();

    await user.click(toggle);
    const browserPane = await screen.findByRole("complementary", { name: "Cloud computer" });
    const browserTab = within(browserPane).getByRole("tab", { name: "Browser" });
    expect(browserTab).toHaveAttribute("aria-selected", "true");
    expect(browserTab.querySelector("[data-browser-dot='browsing']")).not.toBeNull();
  });

  it("keeps teammate sessions on CloudComputerEntry and the SidePane dropdown header", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openTeammateSession(engine, "Teammate browsing");
    await user.type(messageBox(), "Open Acme pricing{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => {
      run.toolStart("nav", "OpenUrl", { url: "https://acme.com/pricing" });
      run.status("is on its cloud computer", true);
      engine.publish(run.sessionId, "computer.update", {
        state: "ready",
        lifecycle: "ready",
        text: "Using the cloud computer",
        page_title: "Acme pricing",
        page_url: "https://acme.com/pricing",
        held_by: "atlas",
        route: "cloud",
      });
    });

    expect(screen.queryByRole("button", { name: "Toggle chat panel" })).toBeNull();
    const computerEntry = screen.getByRole("button", { name: "Cloud computer" });
    expect(computerEntry).toBeVisible();

    const pane = await screen.findByRole("complementary", { name: "Cloud computer" });
    expect(within(pane).getByRole("button", { name: "Showing Cloud computer" })).toBeVisible();
    expect(within(pane).queryByRole("tablist", { name: "Chat panel" })).toBeNull();
  });
});
