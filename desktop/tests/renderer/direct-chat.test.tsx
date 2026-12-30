// Normal Chats (direct_chat): bubble-free thread, live + persisted thinking trace, collapsible
// grouped tool steps, inline approval & question cards, teammate bubbles, and Composer
// model/effort picker.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { AskedQuestion } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { PRICING_DRAFT } from "./fake-execution-reviews";
import { openMainWindow, reachAtlas } from "./open-main-window";
import { engineDoes, openFromRail, openSessionPage, sessionLog } from "./open-session";

const QUESTION: AskedQuestion = {
  question: "Which region should I filter by?",
  options: ["North America", "Europe"],
  answer_kind: "choice",
  presentation: "widget",
};

describe("direct chat", () => {
  it("renders bubble-free, streams deltas, and shows live and persisted collapsible thinking traces", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-10-10T10:00:00Z"));

    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);

    await user.type(messageBox(), "Summarize Q3 pipeline{Enter}");
    const run = await engine.nextRun();

    const createReq = engine.requests.find((req) => req.method === "session.create");
    expect(createReq?.params).toMatchObject({ chat_mode: "direct" });

    const log = sessionLog();
    const promptArticle = log.querySelector<HTMLElement>('article[data-role="rep"]');
    const replyArticle = log.querySelector<HTMLElement>('article[data-role="atlas"]');
    expect(promptArticle?.querySelector(".bg-bubble-user")).not.toBeNull();
    expect(replyArticle).toHaveAttribute("data-direct-reply", "");
    expect(log.querySelector(".bg-bubble-atlas")).toBeNull();

    // Stream live thinking lines across 6 seconds before prose starts.
    await engineDoes(() => run.thought("Checking active opportunities in Q3."));
    expect(within(log).getByRole("button", { name: /Thinking…/ })).toHaveAttribute(
      "aria-expanded",
      "true",
    );
    expect(within(log).getByText("Checking active opportunities in Q3.")).toBeInTheDocument();

    vi.advanceTimersByTime(6_000);
    await engineDoes(() => {
      run.thought("Grouping deals by close month.", 6);
      run.delta("Pipeline is ");
      run.delta("**$420k** across 6 deals.");
    });

    // Once prose arrives, thinking collapses by default to "Thought for 6s".
    const thoughtToggle = within(log).getByRole("button", { name: "Thought for 6s" });
    expect(thoughtToggle).toHaveAttribute("aria-expanded", "false");
    expect(within(log).queryByText("Checking active opportunities in Q3.")).not.toBeInTheDocument();
    expect(within(log).getByText("$420k")).toBeInTheDocument();

    // Expanding shows the full reasoning summary lines.
    await user.click(thoughtToggle);
    expect(thoughtToggle).toHaveAttribute("aria-expanded", "true");
    expect(within(log).getByText("Checking active opportunities in Q3.")).toBeInTheDocument();
    expect(within(log).getByText("Grouping deals by close month.")).toBeInTheDocument();

    await engineDoes(() => {
      engine.title(run.sessionId, "Q3 Pipeline");
      run.complete();
    });
    expect(log.querySelector(".bg-bubble-atlas")).toBeNull();
    expect(screen.queryByRole("button", { name: "Attach repo" })).toBeNull();
    expect(screen.getByRole("button", { name: "Toggle chat panel" })).toBeInTheDocument();
    const replyActions = within(replyArticle as HTMLElement);
    expect(replyActions.getByRole("button", { name: "Copy" })).toBeInTheDocument();
    expect(replyActions.queryByRole("button", { name: "Reply" })).toBeNull();
    expect(replyActions.getByRole("button", { name: "Good answer" })).toBeInTheDocument();
    expect(replyActions.getByRole("button", { name: "Bad answer" })).toBeInTheDocument();
    expect(replyActions.getByRole("button", { name: "Ask it again" })).toBeInTheDocument();

    // Seed a second session to switch away and back, proving persisted thoughts reload cleanly.
    engine.stored.createdWith("other", { chat_mode: "direct" });
    engine.seed(
      "other",
      [
        ["rep", "Hi"],
        ["atlas", "Hello!"],
      ],
      "Other chat",
    );
    await engineDoes(() => engine.pages.changed(["chats"]));
    await openFromRail("Other chat");
    await within(sessionLog()).findByText("Hello!");

    await openFromRail("Q3 Pipeline");
    const persistedToggle = await within(sessionLog()).findByRole("button", {
      name: "Thought for 6s",
    });
    expect(persistedToggle).toHaveAttribute("aria-expanded", "false");
    await user.click(persistedToggle);
    expect(within(sessionLog()).getByText("Checking active opportunities in Q3.")).toBeVisible();
    expect(within(sessionLog()).getByText("Grouping deals by close month.")).toBeVisible();

    vi.useRealTimers();
  });

  it("shows collapsible grouped tool steps in plain words without ever rendering raw tool names", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);

    await user.type(messageBox(), "Check my calendar and notes{Enter}");
    const run = await engine.nextRun();
    const log = within(sessionLog());

    await engineDoes(() =>
      run.toolStart(
        "call-1",
        "calendar_list_events",
        { range: "today" },
        { doing: "Checking your calendar", did: "Checked your calendar" },
      ),
    );
    expect(log.getByRole("button", { name: "Checking your calendar" })).toBeInTheDocument();
    expect(log.queryByText(/calendar_list_events/)).not.toBeInTheDocument();

    await engineDoes(() => {
      run.toolComplete("call-1", "calendar_list_events", true, "Found 3 meetings today.");
      run.toolStart(
        "call-2",
        "search_workspace_notes",
        { query: "Q3" },
        { doing: "Searching your notes", did: "Searched your notes" },
      );
    });
    expect(log.getByRole("button", { name: "Searching your notes" })).toBeInTheDocument();

    await engineDoes(() => {
      run.toolComplete("call-2", "search_workspace_notes", true, "Found 2 matching notes.");
      run.delta("You have 3 meetings and 2 notes.");
      run.complete();
    });

    const stepsToggle = log.getByRole("button", { name: "Searched your notes · 2 steps" });
    expect(stepsToggle).toHaveAttribute("aria-expanded", "false");
    expect(log.queryByText(/calendar_list_events/)).not.toBeInTheDocument();
    expect(log.queryByText(/search_workspace_notes/)).not.toBeInTheDocument();

    await user.click(stepsToggle);
    expect(stepsToggle).toHaveAttribute("aria-expanded", "true");
    expect(log.getByText("Checked your calendar")).toBeInTheDocument();
    expect(stepsToggle.closest("[data-tool-steps]")).toHaveTextContent(
      "Done: Checked your calendar",
    );
    expect(log.getByText("Found 3 meetings today.")).toBeInTheDocument();
    expect(log.getByText("Searched your notes")).toBeInTheDocument();
    expect(log.getByText("Found 2 matching notes.")).toBeInTheDocument();
    expect(log.queryByText(/calendar_list_events/)).not.toBeInTheDocument();
    expect(log.queryByText(/search_workspace_notes/)).not.toBeInTheDocument();
  });

  it("renders inline approval cards and AskUserQuestion cards inside direct replies", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);

    await user.type(messageBox(), "Send the pricing email{Enter}");
    const run = await engine.nextRun();

    const card = { ...PRICING_DRAFT, id: "card-direct-1" };
    engine.tasks.set("task-q1", {
      id: "task-q1",
      parent_id: null,
      session_id: run.sessionId,
      instruction: "Choose region",
      status: "waiting",
      wait_reason: "answer",
      result: "",
      stop_requested: false,
      iterations: 1,
      spent_usd: 0,
      reserved_usd: 0,
      steps: [],
      created_at: 1_760_000_000,
      updated_at: 1_760_000_000,
    });
    engine.handlers["task.questions"] = (_params, { answer }) =>
      answer({
        question_id: "task-q1:v1",
        questions: [QUESTION],
      });

    await engineDoes(() => {
      run.toolStart(
        "call-approve",
        "draft_email",
        {},
        { doing: "Drafting the email", did: "Drafted the email" },
      );
      run.proposeCard("call-approve", card);
      run.toolComplete("call-approve", "draft_email", true, "Ready for your review.");
      engine.publish(run.sessionId, "questions.asked", {
        tool_call_id: "call-q1",
        questions: [QUESTION],
        blocking: true,
      });
      run.delta("Review the draft below and choose a region.");
      run.complete();
    });

    const log = within(sessionLog());
    expect(log.getByRole("region", { name: card.summary })).toBeInTheDocument();
    expect(await log.findByText("Which region should I filter by?")).toBeInTheDocument();
    expect(log.getByRole("button", { name: "North America" })).toBeInTheDocument();
  });

  it("draws a teammate's chat with the user's bubble and Atlas's words as type", async () => {
    const engine = new FakeEngine();
    engine.stored.createdWith("legacy-1", { chat_mode: "teammate" });
    engine.seed(
      "legacy-1",
      [
        ["rep", "Check Acme status"],
        [
          "atlas",
          "Acme is on track.",
          [
            {
              kind: "message",
              tool_call_id: "send-1",
              type: "text",
              content: "Acme is on track.",
              images: [],
              attachment: null,
              voice_memo: false,
            },
          ],
        ],
      ],
      "Legacy Team Chat",
    );

    await openMainWindow({ engine });
    await openFromRail("Legacy Team Chat");

    const log = sessionLog();
    await within(log).findByText("Acme is on track.");
    expect(log.querySelector("[data-direct-reply]")).toBeNull();
    expect(log.querySelector(".bg-bubble-user")).not.toBeNull();
    expect(log.querySelector(".bg-bubble-atlas")).toBeNull();
    expect(log.querySelector('[data-message="atlas"]')).toHaveTextContent("Acme is on track.");
    expect(screen.getByRole("button", { name: "Choose model" })).toBeInTheDocument();
  });

  it("switches model and effort before send and mid-chat, and filters when more than 6 models exist", async () => {
    const engine = new FakeEngine();
    engine.modelKey.takes.add("sk-ant-test");
    engine.modelKey.lists.set("anthropic", {
      listed: true,
      models: [
        { name: "claude-opus-5-5", shown: "Claude Opus 5.5", recommended: true },
        { name: "claude-sonnet-5-5", shown: "Claude Sonnet 5.5", recommended: false },
        { name: "claude-haiku-5-5", shown: "Claude Haiku 5.5", recommended: false },
        { name: "claude-opus-4-6", shown: "Claude Opus 4.6", recommended: false },
        { name: "claude-sonnet-4-6", shown: "Claude Sonnet 4.6", recommended: false },
        { name: "claude-haiku-4-5", shown: "Claude Haiku 4.5", recommended: false },
        { name: "claude-sonnet-4-5", shown: "Claude Sonnet 4.5", recommended: false },
      ],
    });
    engine.modelKey.saved = "sk-ant-test";
    engine.modelKey.view = {
      ...engine.modelKey.view,
      use: "own-key",
      provider: "anthropic",
      model: "claude-sonnet-5-5",
      saved_at: 1_791_550_000,
    };

    const { user } = await openMainWindow({ engine });

    await user.click(screen.getByRole("button", { name: "Start a new chat" }));
    const picker = await screen.findByRole("button", { name: "Choose model" });
    await waitFor(() => expect(picker).toHaveTextContent("Claude Sonnet 5.5"));

    // Open picker before first message: search box should appear (>6 models).
    await user.click(picker);
    const search = await screen.findByRole("searchbox", { name: "Search models" });
    await user.type(search, "opus 5");
    await user.click(screen.getByRole("option", { name: /Claude Opus 5\.5/ }));
    expect(picker).toHaveTextContent("Claude Opus 5.5");

    // Pick High effort before sending.
    await user.click(picker);
    await user.click(screen.getByRole("button", { name: "High" }));
    expect(picker).toHaveTextContent("High");
    await user.keyboard("{Escape}");

    // Send first message: session.create carries chat_mode "direct", model_override, and
    // effort_override.
    const box = screen.getByRole("textbox", { name: "Message Atlas" });
    await user.type(box, "Draft launch memo{Enter}");
    const run = await engine.nextRun();
    const created = engine.requests.find((req) => req.method === "session.create");
    expect(created?.params).toMatchObject({
      chat_mode: "direct",
      model_override: "claude-opus-5-5",
      effort_override: "high",
    });

    await engineDoes(() => {
      engine.title(run.sessionId, "Launch Memo");
      run.complete("Here is the draft.");
    });

    // Switch model and effort mid-chat -> calls session.set_model with fresh request_key.
    await user.click(picker);
    await user.click(screen.getByRole("option", { name: /Claude Haiku 5\.5/ }));
    await waitFor(() => {
      const setModelCalls = engine.requests.filter((req) => req.method === "session.set_model");
      expect(setModelCalls.length).toBeGreaterThanOrEqual(1);
      expect(setModelCalls.at(-1)?.params).toMatchObject({
        session_id: run.sessionId,
        model_override: "claude-haiku-5-5",
        effort_override: "high",
      });
    });

    await user.click(picker);
    await user.click(screen.getByRole("button", { name: "Off" }));
    await waitFor(() => {
      const setModelCalls = engine.requests.filter((req) => req.method === "session.set_model");
      expect(setModelCalls.length).toBeGreaterThanOrEqual(2);
      const last = setModelCalls.at(-1)?.params as {
        model_override?: string | null;
        effort_override?: string | null;
      };
      expect(last.model_override).toBe("claude-haiku-5-5");
      expect(last.effort_override).toBe("none");
      const sentKeys = engine.requestKeys.sent.filter(
        (item) => item.method === "session.set_model",
      );
      expect(sentKeys.length).toBeGreaterThanOrEqual(2);
      expect(sentKeys.at(-1)?.key).toBeTruthy();
      expect(sentKeys.at(-1)?.key).not.toBe(sentKeys.at(-2)?.key);
    });
    expect(picker).toHaveTextContent("Claude Haiku 5.5");
    expect(picker).toHaveTextContent("Off");

    // Reopen session from rail -> keeps chosen model/effort.
    engine.stored.createdWith("other-2", { chat_mode: "direct" });
    engine.seed(
      "other-2",
      [
        ["rep", "Ping"],
        ["atlas", "Pong"],
      ],
      "Second Chat",
    );
    await engineDoes(() => engine.pages.changed(["chats"]));
    await openFromRail("Second Chat");
    await within(sessionLog()).findByText("Pong");
    expect(screen.getByRole("button", { name: "Choose model" })).toHaveTextContent(
      "Claude Sonnet 5.5",
    );

    await openFromRail("Launch Memo");
    await within(sessionLog()).findByText("Here is the draft.");
    const reopenedPicker = screen.getByRole("button", { name: "Choose model" });
    expect(reopenedPicker).toHaveTextContent("Claude Haiku 5.5");
    expect(reopenedPicker).toHaveTextContent("Off");
  });

  it("starts direct sessions from both + New chat and Home's ask box", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);

    // Home ask box starts a direct chat.
    await user.type(messageBox(), "From Home{Enter}");
    const homeRun = await engine.nextRun();
    await engineDoes(() => homeRun.complete("Home answer."));

    // Rail + New chat starts a direct chat.
    await user.click(screen.getByRole("button", { name: "Start a new chat" }));
    await user.type(screen.getByRole("textbox", { name: "Message Atlas" }), "From Rail{Enter}");
    const railRun = await engine.nextRun();
    await engineDoes(() => railRun.complete("Rail answer."));

    const creates = engine.requests.filter((req) => req.method === "session.create");
    expect(creates).toHaveLength(2);
    expect(creates[0]?.params).toMatchObject({ chat_mode: "direct" });
    expect(creates[1]?.params).toMatchObject({ chat_mode: "direct" });
  });

  it("renders the two-row composer on Home and direct chats and forwards Home model and effort", async () => {
    const engine = new FakeEngine();
    engine.modelKey.takes.add("sk-ant-test");
    engine.modelKey.saved = "sk-ant-test";
    engine.modelKey.lists.set("anthropic", {
      listed: true,
      models: [
        { name: "claude-opus-5-5", shown: "Claude Opus 5.5", recommended: true },
        { name: "claude-sonnet-5-5", shown: "Claude Sonnet 5.5", recommended: false },
      ],
    });
    engine.modelKey.view = {
      ...engine.modelKey.view,
      use: "own-key",
      provider: "anthropic",
      model: "claude-sonnet-5-5",
      saved_at: 1_791_550_000,
    };

    const { user } = await openMainWindow({ engine });

    reachAtlas();
    const homeForm = screen.getByRole("textbox", { name: "Ask Atlas" }).closest("form");
    expect(homeForm).toHaveAttribute("data-composer-layout", "two-row");
    const homeToolbar = homeForm?.querySelector<HTMLElement>("[data-composer-toolbar]");
    expect(homeToolbar).not.toBeNull();
    const tb = within(homeToolbar as HTMLElement);
    expect(tb.getByRole("button", { name: "Attach a file" })).toBeInTheDocument();
    expect(tb.getByRole("button", { name: "Talk" })).toBeInTheDocument();
    expect(tb.getByRole("button", { name: "Start" })).toBeDisabled();

    const homePicker = tb.getByRole("button", { name: "Choose model" });
    await waitFor(() => expect(homePicker).toHaveTextContent("Claude Sonnet 5.5"));

    await user.click(homePicker);
    await user.click(await screen.findByRole("option", { name: /Claude Opus 5\.5/ }));
    await user.click(homePicker);
    await user.click(screen.getByRole("button", { name: "Max" }));
    await user.keyboard("{Escape}");

    await user.type(screen.getByRole("textbox", { name: "Ask Atlas" }), "Plan Q4 launch");
    const startBtn = tb.getByRole("button", { name: "Start" });
    expect(startBtn).toBeEnabled();
    await user.click(startBtn);

    const run = await engine.nextRun();
    const createReq = engine.requests.find((req) => req.method === "session.create");
    expect(createReq?.params).toMatchObject({
      chat_mode: "direct",
      model_override: "claude-opus-5-5",
      effort_override: "max",
    });
    await engineDoes(() => run.complete("Launch plan ready."));

    const sessionForm = screen.getByRole("textbox", { name: "Message Atlas" }).closest("form");
    expect(sessionForm).toHaveAttribute("data-composer-layout", "single-row");
    const sessionToolbar = sessionForm?.querySelector<HTMLElement>("[data-composer-toolbar]");
    expect(sessionToolbar).not.toBeNull();
    expect(
      within(sessionToolbar as HTMLElement).getByRole("button", { name: "Choose model" }),
    ).toHaveTextContent("Claude Opus 5.5");
  });

  it("groups models across subscriptions and API providers and honors per-model effort lists", async () => {
    const engine = new FakeEngine();
    engine.modelKey.claudeChoices = [
      {
        name: "claude-opus-5-5",
        shown: "Claude Opus 5.5",
        recommended: true,
        efforts: ["low", "medium", "high"],
      },
      { name: "claude-sonnet-5-5", shown: "Claude Sonnet 5.5", recommended: false, efforts: null },
    ];
    engine.modelKey.codexChoices = [
      {
        name: "gpt-6-luna",
        shown: "GPT-6 Luna",
        recommended: true,
        efforts: ["medium", "high", "xhigh"],
      },
    ];
    engine.modelKey.takes.add("sk-or-test");
    engine.modelKey.saved = "sk-or-test";
    engine.modelKey.lists.set("openrouter", {
      listed: true,
      models: [
        {
          name: "anthropic/claude-sonnet-5.5",
          shown: "OpenRouter Sonnet",
          recommended: true,
          efforts: null,
        },
      ],
    });
    engine.modelKey.view = {
      ...engine.modelKey.view,
      use: "claude-subscription",
      provider: "openrouter",
      model: "anthropic/claude-sonnet-5.5",
      saved_at: 1_791_550_000,
      subscription: {
        name: "claude",
        since: 1_791_550_000,
        sign_in: "program",
        in_config: false,
        note: null,
        model: "claude-sonnet-5-5",
      },
      waterfall: {
        at_limit: "switch",
        backup: {
          name: "chatgpt",
          since: 1_791_550_100,
          sign_in: "program",
          in_config: false,
          note: null,
          model: "gpt-6-luna",
        },
      },
    };

    const { user } = await openMainWindow({ engine });
    reachAtlas();
    const picker = screen.getByRole("button", { name: "Choose model" });
    await waitFor(() => expect(picker).toHaveTextContent("Claude Sonnet 5.5"));

    await user.click(picker);
    const dialog = await screen.findByRole("dialog", { name: "Model and reasoning effort" });
    await within(dialog).findByText("ChatGPT (backup)");
    expect(within(dialog).getByText("Claude")).toBeInTheDocument();
    expect(within(dialog).getByText("OpenRouter")).toBeInTheDocument();

    const effortsAll = within(dialog).getByRole("group", { name: "Reasoning effort" });
    for (const label of ["Off", "Low", "Medium", "High", "Max"]) {
      expect(within(effortsAll).getByRole("button", { name: label })).toBeInTheDocument();
    }

    await user.click(within(effortsAll).getByRole("button", { name: "Max" }));
    await user.click(within(dialog).getByRole("option", { name: /Claude Opus 5\.5/ }));
    expect(picker).toHaveTextContent("Claude Opus 5.5");
    expect(picker).not.toHaveTextContent("Max");

    await user.click(picker);
    const restrictedDialog = await screen.findByRole("dialog", {
      name: "Model and reasoning effort",
    });
    const restrictedEfforts = within(restrictedDialog).getByRole("group", {
      name: "Reasoning effort",
    });
    expect(within(restrictedEfforts).getByRole("button", { name: "Low" })).toBeInTheDocument();
    expect(within(restrictedEfforts).getByRole("button", { name: "Medium" })).toBeInTheDocument();
    expect(within(restrictedEfforts).getByRole("button", { name: "High" })).toBeInTheDocument();
    expect(within(restrictedEfforts).queryByRole("button", { name: "Off" })).toBeNull();
    expect(within(restrictedEfforts).queryByRole("button", { name: "Max" })).toBeNull();
  });

  it("hides ComposerUsageRing on Home and brand-new chats even when lifetime profile tokens are high", async () => {
    const usedEngine = new FakeEngine();
    usedEngine.handlers["cost.read"] = (_params, { answer }) =>
      answer({
        model_billed_usd: 12.5,
        paid_tools_estimated_usd: 0,
        computer_estimated_usd: 0,
        reserved_or_uncertain_usd: 0,
        infrastructure_uncertain: false,
        pricing_configured: true,
        storage_month_estimated_usd: null,
        server_month_estimated_usd: null,
        input_tokens: 3_000_000,
        cached_tokens: 0,
        output_tokens: 200_000,
        reasoning_tokens: 0,
      });
    usedEngine.modelKey.view = {
      ...usedEngine.modelKey.view,
      use: "chatgpt-subscription",
      subscription: {
        name: "chatgpt",
        since: 1_791_550_000,
        sign_in: "program",
        in_config: false,
        note: null,
        model: "gpt-6.2-sol",
      },
    };

    const used = await openMainWindow({ engine: usedEngine });
    expect(screen.queryByRole("button", { name: "Usage" })).toBeNull();

    await used.user.click(screen.getByRole("button", { name: "Start a new chat" }));
    await screen.findByRole("textbox", { name: "Message Atlas" });
    expect(screen.queryByRole("button", { name: "Usage" })).toBeNull();
  });

  it("shows ComposerUsageRing and reset details during subscription failover", async () => {
    const failoverEngine = new FakeEngine();
    const resetsAt = Math.floor(Date.now() / 1000) + 1_800;
    failoverEngine.modelKey.view = {
      ...failoverEngine.modelKey.view,
      use: "claude-subscription",
      subscription: {
        name: "claude",
        since: 1_791_550_000,
        sign_in: "program",
        in_config: false,
        note: null,
        model: "claude-sonnet-5-5",
      },
      waterfall: {
        at_limit: "switch",
        active_fallback: {
          primary: "claude",
          active: "chatgpt",
          resets_at: resetsAt,
        },
        limited_until: resetsAt,
      },
    };
    const failover = await openMainWindow({ engine: failoverEngine });
    reachAtlas();
    const limitRing = await screen.findByRole("button", { name: "Usage" });
    await failover.user.click(limitRing);
    const limitPopover = await screen.findByRole("dialog", { name: "Usage details" });
    expect(within(limitPopover).getByText("Using ChatGPT while Claude resets")).toBeInTheDocument();
    expect(within(limitPopover).getByText(/Resets in/)).toBeInTheDocument();
  });

  it("centers a new Normal Chat with heading above composer, borderless +, and 3 two-line suggestion cards below", async () => {
    const engine = new FakeEngine();
    const { user } = await openMainWindow({ engine });

    await user.click(screen.getByRole("button", { name: "Start a new chat" }));
    const stage = await waitFor(() => {
      const node = document.querySelector<HTMLElement>("[data-centered-new-chat]");
      if (!node) throw new Error("expected centered new chat stage");
      return node;
    });

    const heading = within(stage).getByRole("heading", { name: "What should we work on?" });
    const box = within(stage).getByRole("textbox", { name: "Message Atlas" });
    const form = box.closest("form");
    expect(form).toHaveAttribute("data-composer-layout", "two-row");
    const attach = within(form as HTMLElement).getByRole("button", { name: "Attach a file" });
    expect(attach).toHaveClass("btn-ghost");
    expect(attach).not.toHaveClass("btn-quiet");

    const cardsList = within(stage).getByRole("list", { name: "Or try" });
    const cards = within(cardsList).getAllByRole("button");
    expect(cards).toHaveLength(3);
    expect(cards.map((button) => button.textContent)).toEqual([
      "Prep for my next meetingPull attendees, recent threads, and open items",
      "Catch up on emailSummarize what actually needs a reply today",
      "Research a companyBuild a crisp brief before outreach or a call",
    ]);

    expect(
      heading.compareDocumentPosition(form as HTMLElement) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(
      (form as HTMLElement).compareDocumentPosition(cardsList) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();

    await user.click(within(cardsList).getByRole("button", { name: /Research a company/ }));
    expect(box).toHaveValue("Research ");
    expect(box).toHaveFocus();
    expect(engine.requests.filter((req) => req.method === "prompt.submit")).toEqual([]);
  });

  it("transitions out of centered new chat to the bottom-docked composer when sending the first message", async () => {
    const engine = new FakeEngine();
    const { user } = await openMainWindow({ engine });

    await user.click(screen.getByRole("button", { name: "Start a new chat" }));
    const box = await screen.findByRole("textbox", { name: "Message Atlas" });
    expect(document.querySelector("[data-centered-new-chat]")).not.toBeNull();

    await user.type(box, "Summarize our launch checklist{Enter}");
    const run = await engine.nextRun();

    expect(document.querySelector("[data-centered-new-chat]")).toBeNull();
    expect(within(sessionLog()).getByText("Summarize our launch checklist")).toBeVisible();
    const bottomBox = screen.getByRole("textbox", { name: "Message Atlas" });
    expect(bottomBox).toBe(box);
    expect(bottomBox.closest("form")).toHaveAttribute("data-composer-layout", "single-row");

    await engineDoes(() => run.complete("Checklist summarized."));
    expect(within(sessionLog()).getByText("Checklist summarized.")).toBeVisible();
  });

  it("keeps Chat and Teammate composers single-row until multiline while Atlas Code stays two-row", async () => {
    const engine = new FakeEngine();
    engine.seed(
      "chat-1",
      [
        ["rep", "Hi"],
        ["atlas", "Hello!"],
      ],
      "Quick check",
    );
    engine.seed("code-1", [["rep", "Fix test"]], "Fix test");
    engine.handlers["session.list"] = (_params, { answer }) =>
      answer({
        sessions: engine.stored.listed().map((entry) => ({
          ...entry,
          code: entry.id === "code-1" ? { workspace: "/work/atlas", branch: "main" } : null,
        })),
      });
    engine.handlers["code_session.get"] = ({ session_id }, { answer }) =>
      answer({
        session:
          session_id === "code-1"
            ? {
                session_id: "code-1",
                workspace_root: "/work/atlas",
                branch: "main",
                approval_mode: "ask",
              }
            : null,
      });

    const { user } = await openMainWindow({ engine });

    // Ordinary Chat starts single-row, expands on newline without remounting, returns on clear.
    await user.click(await screen.findByRole("button", { name: "Quick check" }));
    const chatBox = await screen.findByRole("textbox", { name: "Message Atlas" });
    const chatForm = chatBox.closest("form");
    expect(chatForm).toHaveAttribute("data-composer-layout", "single-row");

    await user.click(chatBox);
    await user.type(chatBox, "Line one{Shift>}{Enter}{/Shift}Line two");
    expect(screen.getByRole("textbox", { name: "Message Atlas" })).toBe(chatBox);
    expect(chatBox).toHaveFocus();
    expect(chatForm).toHaveAttribute("data-composer-layout", "two-row");

    await user.clear(chatBox);
    expect(chatForm).toHaveAttribute("data-composer-layout", "single-row");

    // Teammate starts single-row and expands to two-row on multiline input.
    await user.click(screen.getByRole("button", { name: "Atlas" }));
    const teamBox = await screen.findByRole("textbox", { name: "Message Atlas" });
    const teamForm = teamBox.closest("form");
    expect(teamForm).toHaveAttribute("data-composer-layout", "single-row");
    await user.type(teamBox, "Morning{Shift>}{Enter}{/Shift}briefing");
    expect(teamForm).toHaveAttribute("data-composer-layout", "two-row");

    // Atlas Code stays two-row even when empty.
    await user.click(
      within(screen.getByRole("navigation", { name: "Atlas" })).getByRole("button", {
        name: "Code",
      }),
    );
    await user.click(await screen.findByRole("button", { name: "Fix test" }));
    const codeBox = await screen.findByRole("textbox", { name: "Message Atlas" });
    await waitFor(() =>
      expect(codeBox.closest("form")).toHaveAttribute("data-composer-layout", "two-row"),
    );
  });

  it("shows per-chat context window usage in ComposerUsageRing after a turn completes", async () => {
    const engine = new FakeEngine();
    engine.modelKey.view = {
      ...engine.modelKey.view,
      use: "chatgpt-subscription",
      subscription: {
        name: "chatgpt",
        since: 1_791_550_000,
        sign_in: "program",
        in_config: false,
        note: null,
        model: "gpt-6.2-sol",
      },
    };
    const { user } = await openMainWindow({ engine });

    await user.click(screen.getByRole("button", { name: "Start a new chat" }));
    const box = await screen.findByRole("textbox", { name: "Message Atlas" });
    expect(screen.queryByRole("button", { name: "Usage" })).toBeNull();

    await user.type(box, "Reply with pong{Enter}");
    const run = await engine.nextRun();
    const keyReadsBefore = engine.calls.filter((method) => method === "model_key.get").length;

    await engineDoes(() =>
      run.complete("pong", {
        usage: {
          input_tokens: 56_800,
          cached_tokens: 0,
          cache_write_tokens: 0,
          output_tokens: 950,
          reasoning_tokens: 0,
          cost_usd: 0,
        },
      }),
    );

    const usageButton = await screen.findByRole("button", { name: "Usage" });
    await waitFor(() =>
      expect(engine.calls.filter((method) => method === "model_key.get").length).toBeGreaterThan(
        keyReadsBefore,
      ),
    );
    await user.click(usageButton);
    const popover = await screen.findByRole("dialog", { name: "Usage details" });
    expect(within(popover).getByText("Context")).toBeInTheDocument();
    expect(within(popover).getByText("56.8k/500k (11%)")).toBeInTheDocument();
    expect(within(popover).getByText("Measured from the last response.")).toBeInTheDocument();
  });
});
