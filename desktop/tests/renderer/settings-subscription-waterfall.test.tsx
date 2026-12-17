// Settings › Models › Language: dual-subscription fallback waterfall, swapping, individual
// disconnect, and explicit paid API-key fallback confirmation in Session chat.
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";
import { engineDoes, openSessionPage, sessionLog } from "./open-session";

const OPENAI_KEY = "sk-proj-the-users-own-openai-key";

async function openModels(engine = new FakeEngine()) {
  const page = await openMainWindow({ engine });
  await railTo(page.user, "Settings");
  await page.user.click(
    within(screen.getByRole("navigation", { name: "Settings" })).getByRole("button", {
      name: "Models",
    }),
  );
  const section = within(await screen.findByRole("region", { name: "Models" }));
  return { ...page, engine, section };
}

describe("Subscription Fallback Waterfall", () => {
  it("connects a backup subscription, swaps primary and backup, and disconnects cleanly", async () => {
    const engine = new FakeEngine();
    const { user, section } = await openModels(engine);
    const subs = await section.findByRole("region", { name: "Subscriptions" });

    await user.click(within(subs).getByRole("button", { name: /Claude/ }));
    await user.click(within(subs).getByRole("button", { name: "Connect" }));
    expect(await section.findByText("Claude subscription")).toBeVisible();

    await user.click(within(subs).getByRole("button", { name: /ChatGPT/ }));
    await user.click(within(subs).getByRole("button", { name: "Connect as backup" }));

    expect(await section.findByText(/Backup subscription · ChatGPT/)).toBeVisible();
    expect(engine.modelKey.view.subscription?.name).toBe("claude");
    expect(engine.modelKey.view.waterfall?.backup?.name).toBe("chatgpt");

    await user.click(section.getByRole("button", { name: "Swap" }));
    expect(await section.findByText("ChatGPT subscription")).toBeVisible();
    expect(engine.modelKey.view.subscription?.name).toBe("chatgpt");
    expect(engine.modelKey.view.waterfall?.backup?.name).toBe("claude");

    await user.click(within(subs).getByRole("button", { name: /Claude/ }));
    await user.click(within(subs).getByRole("button", { name: "Disconnect" }));
    expect(engine.modelKey.view.subscription?.name).toBe("chatgpt");
    expect(engine.modelKey.view.waterfall?.backup).toBeNull();
  });

  it("asks before falling back to a saved paid API key on plan limit and retries on consent", async () => {
    const engine = new FakeEngine();
    engine.modelKey.takes.add(OPENAI_KEY);
    engine.modelKey.view = {
      ...engine.modelKey.view,
      use: "claude-subscription",
      provider: "openai",
      model: "gpt-6-luna",
      saved_at: 1_800_000_000,
      refused: null,
      subscription: {
        name: "claude",
        since: 1_800_000_000,
        sign_in: "program",
        in_config: false,
        note: null,
        model: "claude-opus-5-5",
      },
      waterfall: { paid_fallback: null },
    };

    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Summarize my inbox{Enter}");
    const first = await engine.nextRun();
    await engineDoes(() =>
      first.fail(
        "Your Claude plan has reached its usage limit for now. Send this again once it resets.",
        { reason: "model_busy" },
      ),
    );

    const log = within(sessionLog());
    expect(
      await log.findByText(/Atlas won't switch to your paid OpenAI API key without asking\./),
    ).toBeVisible();
    expect(engine.modelKey.view.waterfall?.paid_fallback).toBeNull();

    await user.click(log.getByRole("button", { name: "Use OpenAI API key" }));
    const retried = await engine.nextRun();
    expect(engine.modelKey.view.waterfall?.paid_fallback).not.toBeNull();
    expect(engine.modelKey.view.waterfall?.paid_fallback?.provider).toBe("openai");
    await engineDoes(() => retried.send("Inbox summarized via OpenAI."));
    await engineDoes(() => retried.complete());
    expect(await log.findByText("Inbox summarized via OpenAI.")).toBeVisible();
  });
});
