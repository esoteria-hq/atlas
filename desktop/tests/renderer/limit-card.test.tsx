// A chat whose turn waits out a plan's limit: what its card says, each way to go on, and the line
// the chat keeps where another AI took over.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type {
  ModelKeyView,
  PlanLimitWaitView,
  PlanUsageView,
  PlanWindowView,
} from "../../src/contract/generated";
import { aiChangeWords } from "../../src/renderer/lib/ai-change-words";
import { FakeEngine } from "./fake-engine";
import { sayTurn } from "./fake-turn-states";
import { openMainWindow, railTo } from "./open-main-window";
import { engineDoes, openFromRail, openSessionPage, sessionLog } from "./open-session";

const inHours = (hours: number) => Math.floor(Date.now() / 1000) + hours * 3600;
const used = (percent: number): PlanWindowView => ({
  label: "Weekly limit",
  used_percent: percent,
  resets_at: inHours(3),
  model: null,
});
const plan = (
  name: PlanUsageView["name"],
  role: PlanUsageView["role"],
  percent: number,
): PlanUsageView => ({
  name,
  role,
  windows: [used(percent)],
  read_at: Date.now() / 1000,
  limited_until: null,
});
const subscribed = (name: "claude" | "chatgpt", model: string | null = null) => ({
  name,
  since: 1_800_000_000,
  sign_in: "program" as const,
  in_config: false,
  note: null,
  model,
});

interface Setting {
  waits?: Partial<PlanLimitWaitView>;
  plans?: PlanUsageView[];
  view?: Partial<ModelKeyView>;
}

/** An engine with one chat, "Acme", whose turn met Claude's limit and waits. */
function limited({ waits = {}, plans = [], view = {} }: Setting = {}) {
  const engine = new FakeEngine();
  engine.modelKey.view = {
    ...engine.modelKey.view,
    use: "claude-subscription",
    subscription: subscribed("claude"),
    waterfall: { at_limit: "ask", backup: subscribed("chatgpt", "gpt-6-luna") },
    ...view,
  };
  engine.modelKey.usage = { plans, key: null };
  engine.seed("acme", [["rep", "Research Acme"]], "Acme");
  engine.tasks.set("task1", {
    steps: [],
    id: "task1",
    session_id: "acme",
    instruction: "Research Acme",
    parent_id: null,
    status: "waiting",
    wait_reason: "plan-limit",
    plan_limit: {
      plan: "Claude",
      said: "Your Claude plan has reached its usage limit for now.",
      resets_at: inHours(3),
      goes_on_at: null,
      ...waits,
    },
    result: "",
    stop_requested: false,
    iterations: 2,
    spent_usd: 0,
    reserved_usd: 0,
    created_at: 1,
    updated_at: 2,
  });
  return engine;
}

async function openCard(engine: FakeEngine) {
  const { user } = await openMainWindow({ engine });
  await openFromRail("Acme");
  const label = `${engine.tasks.get("task1")?.plan_limit?.plan} is at its limit`;
  const card = within(await screen.findByRole("region", { name: label }));
  return { user, card };
}

const asked = (engine: FakeEngine, method: string) =>
  engine.requests.filter((each) => each.method === method).map((each) => each.params);

describe("A chat at a plan's limit", () => {
  it("offers the other plan first, on the model chosen for it, and to wait", async () => {
    const engine = limited({
      plans: [plan("claude", "primary", 100), plan("chatgpt", "backup", 6)],
    });
    const { user, card } = await openCard(engine);

    expect(card.getByText(/What Atlas has done so far is kept\./)).toBeVisible();
    expect(card.getByRole("button", { name: /^Wait until / })).toBeVisible();
    await user.click(await card.findByRole("button", { name: "Carry on with ChatGPT" }));

    await waitFor(() =>
      expect(asked(engine, "session.set_model")).toEqual([
        expect.objectContaining({ session_id: "acme", model_override: "gpt-6-luna" }),
      ]),
    );
    // The waiting turn goes on: nothing is asked again for the user.
    expect(engine.calls).not.toContain("prompt.submit");
  });

  it("shows as soon as the turn in front of the user meets the limit, and goes when it goes on", async () => {
    const engine = limited();
    const task = engine.tasks.get("task1");
    engine.tasks.clear();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Sum it up{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => {
      if (task) engine.tasks.set("task1", { ...task, session_id: run.sessionId });
      const usage = {
        input_tokens: 0,
        cached_tokens: 0,
        cache_write_tokens: 0,
        output_tokens: 0,
        reasoning_tokens: 0,
        cost_usd: 0,
      };
      engine.publish(run.sessionId, "message.complete", { status: "yielded", text: "", usage });
      sayTurn(engine, run.sessionId, { state: "held" });
    });

    expect(await screen.findByRole("region", { name: "Claude is at its limit" })).toBeVisible();
    expect(screen.queryByText("Continuing…")).toBeNull();

    await engineDoes(() => {
      if (task) engine.tasks.set("task1", { ...task, status: "running", wait_reason: null });
      sayTurn(engine, run.sessionId, { state: "working" });
      run.send("Here is the sum.");
    });
    await waitFor(() =>
      expect(screen.queryByRole("region", { name: "Claude is at its limit" })).toBeNull(),
    );
    expect(within(sessionLog()).getByText("Here is the sum.")).toBeVisible();
  });

  it("waits for the reset when the user would rather, with no main key left to press", async () => {
    const engine = limited();
    const { user, card } = await openCard(engine);

    await user.click(card.getByRole("button", { name: /^Wait until / }));

    expect(await card.findByText(/and Atlas carries on from here by itself\./)).toBeVisible();
    expect(asked(engine, "task.go_on_at_reset")).toEqual([
      expect.objectContaining({ task_id: "task1" }),
    ]);
    expect(card.queryByRole("button", { name: /^Wait until / })).toBeNull();
  });

  it("says when the plan never said when it resets, and offers no wait", async () => {
    const { card } = await openCard(limited({ waits: { resets_at: null } }));

    expect(card.getByText(/It didn't say when it resets\./)).toBeVisible();
    expect(card.queryByRole("button", { name: /^Wait until / })).toBeNull();
    expect(card.getByRole("button", { name: "Try now" })).toBeVisible();
  });

  it("doesn't offer a plan that is used up too", async () => {
    const engine = limited({
      plans: [plan("claude", "primary", 100), plan("chatgpt", "backup", 100)],
    });
    const { card } = await openCard(engine);

    await waitFor(() => expect(engine.calls).toContain("model_key.usage"));
    expect(card.queryByRole("button", { name: /^Carry on with/ })).toBeNull();
  });

  it("asks before it spends on the user's own key", async () => {
    const engine = limited({ view: { provider: "openai", model: "gpt-6-luna", saved_at: 1 } });
    const { user, card } = await openCard(engine);

    expect(await card.findByText(/costs money, so Atlas asks before it uses it/)).toBeVisible();
    expect(engine.modelKey.view.waterfall?.paid_fallback).toBeFalsy();
    await user.click(card.getByRole("button", { name: "Use OpenAI API key" }));

    await waitFor(() =>
      expect(engine.modelKey.view.waterfall?.paid_fallback?.provider).toBe("openai"),
    );
  });

  it("offers a user with one plan the other as a backup", async () => {
    const engine = limited({ view: { waterfall: { at_limit: "switch", backup: null } } });
    const { user, card } = await openCard(engine);

    await user.click(await card.findByRole("button", { name: "Add ChatGPT as a backup" }));

    expect(await screen.findByRole("region", { name: "Subscriptions" })).toBeVisible();
  });

  it("stops for good, and tries at once, when asked to", async () => {
    const engine = limited();
    const { user, card } = await openCard(engine);

    await user.click(card.getByRole("button", { name: "Stop" }));

    await waitFor(() => expect(engine.tasks.get("task1")?.status).toBe("stopped"));
  });
});

const PROGRAMS = [
  { id: "atlas", name: "Atlas Code", kind: "atlas" as const },
  { id: "claude_code", name: "Claude Code", kind: "claude_code" as const },
  { id: "codex", name: "Codex", kind: "codex" as const },
  { id: "antigravity", name: "Antigravity", kind: "acp" as const },
];

/** The same chat, of Atlas Code's on Claude Code, with `installed` on this computer. */
function limitedInCode(plans: PlanUsageView[], installed: string[]) {
  const engine = limited({ waits: { plan: "Claude Code" }, plans });
  const bound = { workspace_root: "/work/atlas", approval_mode: "ask" as const };
  let harness = "claude_code";
  const switched: string[] = [];
  engine.handlers["code_session.get"] = ({ session_id }, { answer }) =>
    answer({ session: { ...bound, session_id, harness } });
  engine.handlers["code_session.harnesses"] = (_params, { answer }) =>
    answer({
      harnesses: PROGRAMS.map((each) => ({ ...each, installed: installed.includes(each.id) })),
    });
  engine.handlers["code_session.update"] = (params, { answer }) => {
    harness = params.harness ?? harness;
    switched.push(harness);
    answer({ session: { ...bound, session_id: params.session_id, harness } });
  };
  return { engine, switched };
}

describe("A coding chat at its program's limit", () => {
  it("carries on with another program in one press", async () => {
    const { engine, switched } = limitedInCode(
      [plan("claude", "primary", 54), plan("chatgpt", "program", 6)],
      ["atlas", "claude_code", "codex", "antigravity"],
    );
    const { user, card } = await openCard(engine);

    await user.click(await card.findByRole("button", { name: "Carry on with Codex" }));

    await waitFor(() => expect(switched).toEqual(["codex"]));
    expect(engine.calls).not.toContain("prompt.submit");
  });

  it("offers no program that isn't here or is used up too", async () => {
    const { engine } = limitedInCode(
      [
        plan("claude", "primary", 54),
        plan("chatgpt", "program", 100),
        plan("gemini", "program", 100),
      ],
      ["atlas", "claude_code", "codex", "antigravity"],
    );
    const { card } = await openCard(engine);

    expect(await card.findByRole("button", { name: "Carry on with Atlas Code" })).toBeVisible();
    await waitFor(() =>
      expect(card.queryByRole("button", { name: /with (Codex|Antigravity)/ })).toBeNull(),
    );
  });

  it("doesn't offer Atlas's own when it runs on the same used-up plans", async () => {
    const { engine } = limitedInCode(
      [plan("claude", "primary", 100), plan("chatgpt", "backup", 100)],
      ["atlas", "claude_code", "codex"],
    );
    const { card } = await openCard(engine);

    await waitFor(() => expect(engine.calls).toContain("model_key.usage"));
    await waitFor(() => expect(card.queryByRole("button", { name: /^Carry on with/ })).toBeNull());
  });
});

describe("Where another AI took over", () => {
  it("shows as it happens, before the new one's first words", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Sum it up{Enter}");
    const run = await engine.nextRun();

    await engineDoes(() => {
      const change = { ai: "ChatGPT", before: "Claude", at_its_limit: true, until: inHours(3) };
      run.parts.push({ kind: "ai_change", ...change });
      engine.publish(run.sessionId, "ai.changed", change);
      run.send("Here is the sum.");
      run.complete();
    });

    const log = within(sessionLog());
    const note = await log.findByText(
      /^Claude is at its limit until .*\. ChatGPT takes it from here$/,
    );
    const words = await log.findByText("Here is the sum.");
    expect(note.compareDocumentPosition(words)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
  });

  it("says no limit when the user switched, and none that is over", () => {
    const now = Date.now();
    const change = { ai: "your OpenAI key", before: "Codex", at_its_limit: false, until: null };
    expect(aiChangeWords(change, now)).toBe("Your OpenAI key takes it from here");
    expect(aiChangeWords({ ...change, at_its_limit: true, until: now / 1000 - 60 }, now)).toBe(
      "Codex was at its limit. Your OpenAI key took it from here",
    );
  });
});

describe("Settings", () => {
  it("lets the user choose what happens when a plan runs out", async () => {
    const engine = limited();
    const { user } = await openMainWindow({ engine });
    await railTo(user, "Settings");
    const sections = within(screen.getByRole("navigation", { name: "Settings" }));
    await user.click(sections.getByRole("button", { name: "Models" }));

    const choice = within(await screen.findByRole("radiogroup", { name: "When a plan runs out" }));
    await user.click(choice.getByRole("radio", { name: "Wait" }));

    expect(await screen.findByText(/Chats wait for the plan to reset/)).toBeVisible();
    expect(engine.modelKey.view.waterfall?.at_limit).toBe("wait");
  });
});
