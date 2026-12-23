// What is left of the user's plans, in the composer's ring, the model picker, Settings and Atlas
// Code.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ModelKeyView, PlanUsageView, PlanWindowView } from "../../src/contract/generated";
import { planAnswering, planOfModel, tightest, usedWords } from "../../src/renderer/api/plan-usage";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";
import { engineDoes, openSessionPage } from "./open-session";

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
    waterfall: { at_limit: "switch", backup: backup ? subscribed("chatgpt") : null },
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

  it("says nothing of another plan's limit in a chat on one with room", async () => {
    const engine = onPlans([{ ...CLAUDE, limited_until: soon() }, CHATGPT]);
    engine.modelKey.view.waterfall = {
      ...engine.modelKey.view.waterfall,
      at_limit: "ask",
      limited_until: soon(),
    };
    const { user } = await openMainWindow({ engine });
    await user.click(await screen.findByRole("button", { name: "Choose model" }));
    const models = await screen.findByRole("listbox", { name: "Available models" });
    const onChatGPT = models.querySelector<HTMLElement>('[data-model-group="sub:chatgpt"]');
    if (!onChatGPT) throw new Error("ChatGPT's models aren't listed");
    const [first] = await within(onChatGPT).findAllByRole("option");
    if (first) await user.click(first);

    expect(screen.getByRole("button", { name: "Usage" })).toHaveAttribute(
      "title",
      "ChatGPT 5-hour limit: 6% used",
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
    // Told to wait or to ask, Atlas doesn't switch, so nothing says it did.
    expect(planAnswering([limited(CLAUDE), CHATGPT], "claude", "wait")).toBe("claude");
    expect(planAnswering([limited(CLAUDE), CHATGPT], "claude", "ask")).toBe("claude");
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
