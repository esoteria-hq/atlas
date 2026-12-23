// Settings › Models › Language: dual-subscription fallback waterfall, swapping and individual
// disconnect.
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";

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
});
