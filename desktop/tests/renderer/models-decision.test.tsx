// Settings › Models › Decision: None, Language filter, and any dedicated decision provider.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";

async function openDecision(engine = new FakeEngine()) {
  const page = await openMainWindow({ engine });
  await railTo(page.user, "Settings");
  await screen.findByRole("heading", { level: 1, name: "Settings" });
  const nav = screen.getByRole("navigation", { name: "Settings" });
  await page.user.click(within(nav).getByRole("button", { name: "Models" }));
  const section = await screen.findByRole("region", { name: "Models" });
  await page.user.click(within(section).getByRole("radio", { name: "Decision" }));
  await within(section).findByText("Active decision model");
  return { ...page, engine, section };
}

describe("Settings › Models › Decision", () => {
  it("switches between None (direct to language model) and Filter with my language model", async () => {
    const engine = new FakeEngine();
    const { user, section } = await openDecision(engine);

    const noneRadio = within(section).getByRole("radio", {
      name: /None \(direct to language model\)/,
    });
    const sameRadio = within(section).getByRole("radio", {
      name: /Filter with my language model/,
    });
    expect(noneRadio).toHaveAttribute("aria-checked", "true");

    await user.click(sameRadio);
    await waitFor(() => expect(sameRadio).toHaveAttribute("aria-checked", "true"));
    expect(
      engine.requests.some(
        (req) =>
          req.method === "decision.choose" &&
          (req.params as { provider?: string }).provider === "llm",
      ),
    ).toBe(true);

    await user.click(within(section).getByRole("button", { name: "Set to None" }));
    await waitFor(() => expect(noneRadio).toHaveAttribute("aria-checked", "true"));
  });

  it("configures any dedicated provider including Perplexity custom model, OpenAI key reuse, and local server", async () => {
    const engine = new FakeEngine();
    const { user, section } = await openDecision(engine);

    await user.click(within(section).getByRole("button", { name: /Perplexity/ }));
    await user.selectOptions(
      within(section).getByLabelText("Perplexity decision model"),
      "__custom__",
    );
    await user.type(
      within(section).getByLabelText("Perplexity custom model ID"),
      "sonar-reasoning",
    );
    await user.type(within(section).getByLabelText("Perplexity API key"), "pplx-live-key-9999");
    await user.click(within(section).getByRole("button", { name: "Use for decisions" }));

    await waitFor(() =>
      expect(within(section).getByText("Perplexity · sonar-reasoning")).toBeInTheDocument(),
    );

    await user.click(within(section).getByRole("button", { name: /OpenAI/ }));
    await user.click(within(section).getByRole("button", { name: "Use for decisions" }));
    await waitFor(() =>
      expect(within(section).getByText("OpenAI · gpt-5-mini")).toBeInTheDocument(),
    );

    await user.click(
      within(section).getByRole("button", { name: /Local server \(Ollama \/ LM Studio\)/ }),
    );
    await user.type(
      within(section).getByLabelText("Local server (Ollama / LM Studio) base URL"),
      "http://127.0.0.1:11434/v1",
    );
    await user.click(within(section).getByRole("button", { name: "Use for decisions" }));
    await waitFor(() =>
      expect(
        within(section).getByText("Local server (Ollama / LM Studio) · qwen3:4b"),
      ).toBeInTheDocument(),
    );
  });

  it("clicks Stop using and Remove key inside DecisionProviderForm without also submitting the form", async () => {
    const engine = new FakeEngine();
    const { user, section } = await openDecision(engine);

    await user.click(within(section).getByRole("button", { name: /Perplexity/ }));
    await user.type(within(section).getByLabelText("Perplexity API key"), "pplx-live-key-9999");
    await user.click(within(section).getByRole("button", { name: "Use for decisions" }));
    await waitFor(() =>
      expect(within(section).getByText("Perplexity · sonar")).toBeInTheDocument(),
    );

    const beforeStop = engine.requests.length;
    await user.click(within(section).getByRole("button", { name: /Perplexity/ }));
    await user.click(within(section).getByRole("button", { name: "Stop using" }));
    await waitFor(() =>
      expect(
        within(section).getByText("None · Triggers go straight to your Language model"),
      ).toBeInTheDocument(),
    );
    const afterStop = engine.requests
      .slice(beforeStop)
      .filter((req) => req.method === "decision.choose");
    expect(afterStop.map((req) => req.params)).toEqual([{ provider: "off" }]);

    const beforeRemove = engine.requests.length;
    await user.click(within(section).getByRole("button", { name: /Perplexity/ }));
    await user.click(within(section).getByRole("button", { name: "Remove key" }));
    await waitFor(() =>
      expect(within(section).queryByRole("button", { name: "Remove key" })).toBeNull(),
    );
    const afterRemove = engine.requests.slice(beforeRemove);
    expect(
      afterRemove.filter((req) => req.method === "decision.remove_key").map((req) => req.params),
    ).toEqual([{ provider: "perplexity" }]);
    expect(afterRemove.filter((req) => req.method === "decision.choose")).toEqual([]);
  });
});
