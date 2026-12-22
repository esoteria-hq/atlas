// What is left of the user's plans, in the composer's ring, the model picker, Settings and Atlas
// Code; and carrying the work on with another AI when one runs out.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ModelKeyView, PlanUsageView, PlanWindowView } from "../../src/contract/generated";
import { planAnswering, planOfModel, tightest, usedWords } from "../../src/renderer/api/plan-usage";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";
import { engineDoes, openSessionPage, sessionLog } from "./open-session";

const soon = () => Math.floor(Date.now() / 1000) + 3 * 60 * 60;
const limit = (label: string, used: number, model: string | null = null): PlanWindowView => ({
  label,
  used_percent: used,
  resets_at: soon(),
  model,
});
const plan = (
  name: PlanUsageView["name"],
  role: PlanUsageView["role"],
  windows: PlanWindowView[],
): PlanUsageView => ({
  name,
  role,
  windows,
  read_at: windows.length > 0 ? Date.now() / 1000 : null,
  limited_until: null,
});

const subscribed = (name: "claude" | "chatgpt") => ({
  name,
  since: 1_800_000_000,
  sign_in: "program" as const,
  in_config: false,
  note: null,
  model: null,
});

/** An engine whose chats run on Claude, with ChatGPT behind it when `backup`. */
function onPlans(plans: PlanUsageView[], { backup = true } = {}) {
  const engine = new FakeEngine();
  const view: ModelKeyView = {
    ...engine.modelKey.view,
    use: "claude-subscription",
    subscription: subscribed("claude"),
    waterfall: { backup: backup ? subscribed("chatgpt") : null },
  };
  engine.modelKey.view = view;
  engine.modelKey.usage = { plans, key: null };
  return engine;
}

const CLAUDE = plan("claude", "primary", [
  limit("5-hour limit", 12),
  limit("Weekly limit", 54),
  limit("Weekly limit", 97, "Fable"),
]);
const CHATGPT = plan("chatgpt", "backup", [limit("5-hour limit", 6)]);

async function openRing(engine: FakeEngine) {
  const page = await openMainWindow({ engine });
  const ring = await screen.findByRole("button", { name: "Usage" });
  await page.user.click(ring);
  return { ...page, ring, details: within(screen.getByRole("dialog", { name: "Usage details" })) };
}

describe("The composer's ring", () => {
  it("says what is left of every plan before any limit is met", async () => {
    const { ring, details } = await openRing(onPlans([CLAUDE, CHATGPT]));

    expect(ring).toHaveAttribute("title", "Claude weekly limit: 54% used");
    const claude = within(details.getByRole("region", { name: "Claude plan" }));
    expect(claude.getByText("In use")).toBeVisible();
    expect(claude.getByRole("meter", { name: "5-hour limit" })).toHaveAttribute(
      "aria-valuenow",
      "12",
    );
    expect(claude.getByText("Weekly limit, Fable")).toBeVisible();
    expect(claude.getAllByText(/^Resets (today|tomorrow) /)).toHaveLength(3);
    const chatgpt = within(details.getByRole("region", { name: "ChatGPT plan" }));
    expect(chatgpt.getByText("Backup")).toBeVisible();
    expect(chatgpt.getByText("6% used")).toBeVisible();
  });

  it("says a plan can't tell, never that none of it is used", async () => {
    const { details } = await openRing(onPlans([CLAUDE, plan("chatgpt", "backup", [])]));

    const chatgpt = within(details.getByRole("region", { name: "ChatGPT plan" }));
    expect(chatgpt.getByText("ChatGPT can't say how much is used right now.")).toBeVisible();
    expect(chatgpt.queryByRole("meter")).toBeNull();
    expect(chatgpt.queryByText(/%/)).toBeNull();
  });

  it("says when a reading is old", async () => {
    const { details } = await openRing(
      onPlans([{ ...CLAUDE, read_at: Date.now() / 1000 - 20 * 60 }]),
    );
    expect(details.getByText(/^As of (today|yesterday) /)).toBeVisible();
  });

  it("says what the user's own key spent, against its cap", async () => {
    const engine = onPlans([CLAUDE]);
    engine.modelKey.usage.key = { shown: "Gemini", today_usd: 1.2, daily_cap_usd: 5 };
    const { details } = await openRing(engine);
    expect(details.getByText("Gemini key, last 24 hours")).toBeVisible();
    expect(details.getByText("$1.20 of $5.00")).toBeVisible();
  });

  it("reads again when a reply ends", async () => {
    const engine = onPlans([CLAUDE]);
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Hi{Enter}");
    const run = await engine.nextRun();
    engine.modelKey.usage.plans = [plan("claude", "primary", [limit("Weekly limit", 83)])];
    await engineDoes(() => run.complete("Hello."));

    // Nearly used up, the plan takes the ring over from the chat's context.
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Usage" })).toHaveAttribute(
        "title",
        "Claude weekly limit: 83% used",
      ),
    );
  });

  it("leads to the plans in Settings", async () => {
    const { user, details } = await openRing(onPlans([CLAUDE]));
    await user.click(details.getByRole("button", { name: "Plans and models" }));
    expect(await screen.findByRole("region", { name: "Claude limits" })).toBeVisible();
  });
});

describe("Which plan has room", () => {
  it("shows beside each plan's models where one is picked", async () => {
    const { user } = await openMainWindow({ engine: onPlans([CLAUDE, CHATGPT]) });
    await user.click(await screen.findByRole("button", { name: "Choose model" }));

    const models = await screen.findByRole("listbox", { name: "Available models" });
    await waitFor(() =>
      expect(models.querySelector('[data-model-group="sub:claude"]')).toHaveTextContent(
        "Claude54% used",
      ),
    );
    expect(models.querySelector('[data-model-group="sub:chatgpt"]')).toHaveTextContent(
      "ChatGPT (backup)6% used",
    );
  });

  it("shows under each connected plan in Settings, and nowhere for one that isn't", async () => {
    const { user } = await openMainWindow({ engine: onPlans([CLAUDE], { backup: false }) });
    await railTo(user, "Settings");
    const sections = within(screen.getByRole("navigation", { name: "Settings" }));
    await user.click(sections.getByRole("button", { name: "Models" }));

    const limits = within(await screen.findByRole("region", { name: "Claude limits" }));
    expect(limits.getByText("54% used")).toBeVisible();
    expect(screen.queryByRole("region", { name: "ChatGPT limits" })).toBeNull();
  });

  it("says in the picker which plan answers while the chosen one resets", async () => {
    const { details } = await openRing(onPlans([{ ...CLAUDE, limited_until: soon() }, CHATGPT]));
    expect(screen.getByRole("button", { name: "Choose model" })).toHaveTextContent(
      "ChatGPT for now",
    );
    const chatgpt = within(details.getByRole("region", { name: "ChatGPT plan" }));
    expect(chatgpt.getByText("In use")).toBeVisible();
  });

  it("answers for a chat pinned to the backup too, and stays put with nowhere to go", () => {
    const limited = (each: PlanUsageView) => ({ ...each, limited_until: soon() });
    expect(planAnswering([CLAUDE, CHATGPT], "chatgpt")).toBe("chatgpt");
    expect(planAnswering([CLAUDE, limited(CHATGPT)], "chatgpt")).toBe("claude");
    expect(planAnswering([limited(CLAUDE), limited(CHATGPT)], "claude")).toBe("claude");
    expect(planAnswering([limited(CLAUDE)], null)).toBe("claude");
    expect(planAnswering([], "claude")).toBeNull();
  });

  it("is judged by the limits that hold for any model", () => {
    expect(tightest(CLAUDE)?.used_percent).toBe(54);
    expect(usedWords(limit("Weekly limit", 99.7))).toBe("99% used");
    expect(usedWords(limit("Weekly limit", 100))).toBe("100% used");
  });

  it.each([
    ["claude-opus-5-5", "claude"],
    ["sonnet", "claude"],
    ["gpt-6-luna", "chatgpt"],
    ["anthropic/claude-opus-5.5", null],
    ["gemini-3.8-flash", null],
    [null, null],
  ])("knows %s runs on %s", (model, name) => {
    expect(planOfModel(model)).toBe(name);
  });
});

const AT_ITS_LIMIT =
  "Claude Code has reached its plan's usage limit for now. Carry on with another coding agent, or send this again once it resets.";

/** A chat of Atlas Code's on Claude Code, whose first turn meets the plan's limit. */
async function limitedInCode(plans: PlanUsageView[], installed: string[]) {
  const engine = onPlans(plans);
  const bound = { workspace_root: "/work/atlas", approval_mode: "ask" as const };
  let harness = "claude_code";
  const switched: string[] = [];
  engine.handlers["code_session.get"] = ({ session_id }, { answer }) =>
    answer({ session: { ...bound, session_id, harness } });
  engine.handlers["code_session.harnesses"] = (_params, { answer }) =>
    answer({
      harnesses: [
        { id: "atlas", name: "Atlas Code", kind: "atlas" as const, installed: true },
        { id: "claude_code", name: "Claude Code", kind: "claude_code" as const },
        { id: "codex", name: "Codex", kind: "codex" as const },
        { id: "antigravity", name: "Antigravity", kind: "acp" as const },
      ].map((each) => ({ ...each, installed: installed.includes(each.id) })),
    });
  engine.handlers["code_session.update"] = (params, { answer }) => {
    harness = params.harness ?? harness;
    switched.push(harness);
    answer({ session: { ...bound, session_id: params.session_id, harness } });
  };
  const { user, messageBox } = await openSessionPage(engine);
  await user.type(messageBox(), "Fix the totals{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => run.fail(AT_ITS_LIMIT, { reason: "model_busy" }));
  return { engine, user, switched, log: within(sessionLog()) };
}

describe("When a plan runs out", () => {
  it("carries a coding chat on with another program in one press, keeping what was done", async () => {
    const { engine, user, switched, log } = await limitedInCode(
      [CLAUDE, plan("chatgpt", "program", [limit("5-hour limit", 6)])],
      ["atlas", "claude_code", "codex", "antigravity"],
    );

    await user.click(await log.findByRole("button", { name: "Carry on with Codex" }));

    const again = await engine.nextRun();
    expect(switched).toEqual(["codex"]);
    // A message of its own: asking the question again would take back the stopped turn's work.
    expect(again.prompt).toBe("Carry on from where this stopped.");
    expect(log.getByText("Fix the totals")).toBeVisible();
  });

  it("offers no program that isn't here or is used up too", async () => {
    const { log } = await limitedInCode(
      [CLAUDE, plan("chatgpt", "program", [limit("5-hour limit", 100)])],
      ["atlas", "claude_code", "codex"],
    );

    expect(await log.findByRole("button", { name: "Carry on with Atlas Code" })).toBeVisible();
    await waitFor(() =>
      expect(log.queryByRole("button", { name: "Carry on with Codex" })).toBeNull(),
    );
    expect(log.queryByRole("button", { name: /Antigravity/ })).toBeNull();
  });

  it("doesn't offer Atlas's own when it runs on the same used-up plans", async () => {
    const full = [limit("Weekly limit", 100)];
    const { log } = await limitedInCode(
      [plan("claude", "primary", full), plan("chatgpt", "backup", full)],
      ["atlas", "claude_code", "codex"],
    );
    expect(await log.findByRole("button", { name: "Try again" })).toBeVisible();
    await waitFor(() => expect(log.queryByRole("button", { name: /^Carry on with/ })).toBeNull());
  });

  it("offers a user with one plan the other as a backup", async () => {
    const engine = onPlans([CLAUDE], { backup: false });
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Sum it up{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() =>
      run.fail("Your Claude plan has reached its usage limit for now.", { reason: "model_busy" }),
    );

    const add = await within(sessionLog()).findByRole("button", {
      name: "Add ChatGPT as a backup",
    });
    await user.click(add);
    expect(await screen.findByRole("region", { name: "Subscriptions" })).toBeVisible();
  });
});
